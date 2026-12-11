---
name: project-gantt
description: Manage the user's multi-project schedule and Gantt chart in their Obsidian vault (bruski_brain). It adds, moves, extends and completes tasks and milestones, cascades delays through dependencies, answers questions like "what's due", "what's overdue" and "what slips if X is late", adds projects and dashboard views, and syncs dated items with Todoist. Use it whenever the user talks about their schedule, timeline, Gantt, deadlines, milestones, project plans, rescheduling, delays, "push X back", "how does my week or month look", or planning across their projects (AERONET, CBG, Podcast Brain, Personal Cloud Hub, career and others), even if they don't say "Gantt".
---

# Project Gantt

The user keeps one schedule for all their projects as plain Markdown checklist lines in this vault. Dataview turns those lines into Mermaid Gantt charts that always count from today. Your job is to keep those lines correct, so that the charts and your answers both tell the truth about the plan.

## Where things live

In the vault (paths from the vault root):

| What | Path |
|---|---|
| Task data, one heading per project | `20 Outputs/Projects/Schedule Tasks.md` |
| Dashboard with the chart views | `20 Outputs/Projects/Project Schedule.md` |
| Chart renderer, a deployed copy that `dv.view` loads | `scripts/gantt-window.js` |

In this skill's own directory (the base directory you were given when the skill loaded; below it's called `<skill>`):

| What | Path |
|---|---|
| Helper for reading, checking and shifting | `<skill>/scripts/schedule.py` |
| Master copy of the chart renderer | `<skill>/assets/gantt-window.js` |
| Todoist sync procedure and project mapping | `<skill>/references/todoist.md` |

The vault is usually the current working directory. If you aren't inside it, use `$OBSIDIAN_VAULT`, or ask the user where it is and pass `--vault`.

### Setup check (first use on a device)

Dataview can only load scripts that are inside the vault, so the vault needs its own copy of the renderer. On a new device the copy may be missing: Obsidian Sync skips `.js` files unless "Sync all other types" is turned on. Make sure the vault copy matches the master:

```bash
cmp -s "<skill>/assets/gantt-window.js" scripts/gantt-window.js || cp "<skill>/assets/gantt-window.js" scripts/gantt-window.js
```

If you change the renderer, edit the master in `<skill>/assets/`, copy it into the vault, and tell the user the change also needs committing in the `bruski-claude-plugins` repo.

Schedule items may also sit in other notes, such as a project note. Every checklist line in the vault with a `start::`, `after::` or `milestone::` field is on the chart. So when you look for a task, search the vault and don't assume it's in Schedule Tasks; `schedule.py list` reports each item's file and line.

## The task line format

```markdown
## AERONET
- [ ] BOS SDR receiver setup [after:: aero2] [dur:: 14d] [id:: aero3]
```

| Field | Meaning |
|---|---|
| `start:: YYYY-MM-DD` | first day |
| `due:: YYYY-MM-DD` | last day, inclusive. Wins over `dur` if both are set |
| `dur:: 10d` / `2w` | length in calendar days or weeks; only `d` and `w` are understood. Default 1d |
| `after:: id` (or `id1, id2`) | starts the day after the latest of those tasks ends |
| `start::` together with `after::` | the later of the two wins, so a `start::` here means "not before this date" |
| `id:: aero3` | needed only if something depends on the task. Use a project prefix + number, unique across the vault |
| `milestone:: true` | a single-date diamond on `due::`, or on the date its `after::` resolves to |
| `crit:: true` | drawn red as critical |
| `project:: Name` | overrides the heading as the project name |
| `todoist:: 123…` | the linked Todoist task id, written by the Todoist sync |
| `[x]` | done: drawn grey and left out of reviews |

Durations are calendar days, not working days. The chart does the same, so keep it that way.

## Always work from the helper's output

Dependency chains make dates easy to get wrong in your head. `schedule.py` resolves them exactly the way the chart does, so run it rather than working dates out yourself. Run it from the vault root:

```bash
S="<skill>/scripts/schedule.py"     # substitute the real skill directory
python3 $S list                      # next 14 days, plus anything overdue
python3 $S list --days 60 --offset 60   # a window starting 60 days from now
python3 $S list --project AERONET --days 120
python3 $S list --status overdue
python3 $S list --json               # for further processing
python3 $S check                     # problems: bad refs, cycles, duplicate ids, overdue
python3 $S downstream cbg2           # everything that moves if cbg2 moves
python3 $S ids                       # ids in use, before you pick a new one
python3 $S shift aero2 5             # dry run: move a task 5 days later (negative = earlier)
python3 $S shift "project:Podcast Brain" 7 --apply
python3 $S extend aero2 5 --apply    # make a task 5 days longer (negative = shorter)
```

`shift` and `extend` print every task whose dates change, including tasks in other projects, as `old ⇒ new`. Without `--apply` they change nothing.

## Jobs

### Reviewing the schedule
Examples: "what's on this week", "anything overdue", "how does February look", "what slips if the paper draft takes longer".

1. Run `list` over the window the question implies; for "what if" questions, run `downstream` or a dry-run `shift`/`extend`.
2. Answer in the conversation, grouped by project and in date order, using real dates and saying "in progress", "overdue" or "starts Dec 20" plainly.
3. Point out what actually needs attention: overdue items, critical tasks starting soon, milestones in the window, and two big tasks in one project overlapping.

A what-if question doesn't change the file; stay with dry runs unless the user asks for the change.

### Moving and resizing tasks
- "X moves to / starts on date": shift by the difference.
- "X is delayed N days": `shift`.
- "X will take N more days": `extend`.

Do a dry run first. If the cascade reaches a milestone, a `crit` task or another project, say so in your reply, because that's what the user most needs to know. Then apply: the user asked for the change, and the vault keeps file history.

Shifting a task that has only `after::` adds a `start::` that holds it later than its dependency, and the helper notes this. A task can't move earlier than its dependency; then shift the dependency, or ask the user whether to remove the link.

### Adding tasks and projects
- Put the task under its project's heading in Schedule Tasks. A new project gets a new `## Project Name` heading with its tasks below it, in date order.
- When one step follows another ("then", "after that"), chain them with `after::` and `dur::` rather than fixed dates, so that later delays carry through. Use fixed `start::`/`due::` only for real calendar dates such as deadlines, events or a stated start date.
- Give a task an `id::` only when something depends on it. Run `ids` first to avoid clashes.
- If the user gives no length, ask, or use a sensible guess and say which guess you made.
- Keep `:`, `;` and `#` out of names: the chart removes them, so the label would read differently from the note. Don't start a name with a date.

### Completing tasks
Change `- [ ]` to `- [x]`. If a task with dependents finished early or late, its `due::`/`dur::` still defines when its dependents start. Ask whether to set its real end date (`extend` with a negative or positive number), so the downstream plan moves to match.

### Dashboard views
Each view in `Project Schedule.md` is one block:

````markdown
## Next Quarter

```dataviewjs
await dv.view("scripts/gantt-window", { days: 90, lookback: 0, hideDone: true, table: false })
```
````

The options are `days` (window length), `offset` (start this many days from today; negative looks back), `lookback` (past days to include, default 7), `source` (a Dataview source such as `'"20 Outputs/Projects"'`, to limit the scan), `hideDone`, `table` (task list under the chart), `title`, `order` and `statuses`.

Projects are matched to their **main note**: a note named exactly like the project heading (or `project::`) whose properties include `status` and/or `importance`, such as `AERONET.md` with `status: active` and `importance: 4`. By default (`order: "importance"`) sections are listed by importance, 5 first, and labelled `AERONET ★4`; `order: "start"` lists them by earliest task. By default every project is drawn except those whose main note says `status: archived`; `statuses: ["active", "planned"]` draws only those. Projects without a main note are always drawn, last. When the user archives a project, its open lines should be ticked or removed anyway (see the vault's `AGENTS.md`), so `check` and reviews stay clean. To show one project only, keep its tasks in their own note and pass that note as `source`. Add a view as a new `##` section. Change the renderer only if the user wants the renderer itself changed, and then follow the steps under Setup check.

### Todoist sync
Read `<skill>/references/todoist.md` before you do it. The short version: Todoist is where daily to-dos live, and the vault stays the master copy for dates. Push only what the user agrees to, and record each Todoist id on the vault line, so a later sync updates the task rather than creating a duplicate.

## After every edit

1. Run `python3 $S check`. It should report no new problems.
2. Tell the user what changed: each task with old and new dates, and any downstream effect. Then point them to the dashboard: `20 Outputs/Projects/Project Schedule.md`. Dataview re-renders on its own, so they may only need to look at it again.

## Vault conventions to keep

This vault has an `AGENTS.md`; the rules that matter here:
- Don't add tags. Schedule notes carry none, and topics are expressed through links and headings.
- Link with Obsidian wiki links (`[[AERONET Meeting]]`) when you mention notes.
- Keep existing filenames, and leave lines you weren't asked to change alone. In particular, don't "tidy" other tasks' dates.
