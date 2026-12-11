# Todoist sync

Todoist holds the user's daily to-dos; the vault Gantt holds the plan. They overlap only for dated work that is coming up soon. The vault is the master copy for dates. Todoist is mainly where completion happens.

Writing to Todoist changes the user's real task list, and the changes reach their phone. So show the plan and get a yes before any `td` command that writes (`add`, `update`, `complete`, `reschedule`, `delete`). Reading (`list`, `view`, `completed list`) needs no confirmation. The `todoist-cli` skill documents the `td` CLI in full; load it if you need a command not shown here.

## Project mapping

| Gantt project (vault heading) | Todoist project | Task prefix |
|---|---|---|
| AERONET | NUWiNS | `[AERONET] ` |

If a Gantt project isn't in this table, ask the user which Todoist project it belongs to (or whether to skip it) and add a row here, so you don't have to ask again.

## Push: vault → Todoist

1. Pick the candidates: not done, starting or due within the next 14 days (or the window the user names), and no `todoist::` field yet.
   ```bash
   python3 $S list --days 14 --json
   ```
2. Show the user the list of tasks you would create, then wait for a yes.
3. Create each task:
   - Normal task: due = its start date, deadline = its last day.
   - Milestone: due = its date.
   ```bash
   td task add "[AERONET] BOS SDR receiver setup" --project "NUWiNS" --due 2026-12-15 --deadline 2026-12-28 --json
   ```
4. Take the `id` from the JSON output and write it onto the vault line as `[todoist:: <id>]`. This is how the next sync recognizes the task and avoids creating a duplicate.

## Update: dates changed in the vault

After a `shift` or `extend`, the lines that have a `todoist::` field and whose dates moved are out of date in Todoist. Offer to update them:

```bash
td task update id:<todoist id> --due <new start> --deadline <new last day>
```

## Pull: Todoist → vault

- **Completions:** for each open vault line with a `todoist::` field, check whether the Todoist task is done (`td task view id:<id> --json`, or `td completed list --since <date>`). Where it is, tick `[x]` in the vault. That's a local edit and needs no confirmation, but list what you ticked.
- **New dated Todoist tasks:** if the user wants some on the Gantt, list them (`td task list --project "<name>" --json`). Let the user pick which ones, and add them as checklist lines with `start::`/`dur::` and `todoist::`. Todoist only has a due date, so ask how long each one takes, or use 1d.

Keep the two in step one way per field: dates flow from the vault to Todoist, and completion flows from Todoist to the vault. If a date was changed in Todoist, ask the user which date is right; don't overwrite either side silently.
