---
name: manage-inbox-notes
description: Process and distribute everything in the Obsidian vault's 00 Inbox/ folder. Reads vault rules from README.md and AGENTS.md, then classifies each inbox note (diary, block, component, or output, including project notes), enriches it with proper frontmatter and wiki links to related existing notes, and moves it to the correct vault location. Excalidraw drawings move unchanged to Excalidraw/, project schedule lines are preserved verbatim, other non-note files are left in place, and stubs, duplicates and same-day diary conflicts are reported with a proposed resolution instead of being guessed at. Invoke this skill whenever the user asks to process, manage, triage, clean up, or distribute inbox notes — or whenever they want to push captures into the knowledge base.
---

# manage-inbox-notes

Process every file in `00 Inbox/` and distribute it into the correct vault location, following the vault's own rules. Only plain Markdown notes are classified and enriched; drawings and other files are handled separately so they are never damaged. Anything that needs the user's judgment goes into the report, never into the notes.

## Step 1: Orient

Read these three files **from disk** in the vault root before doing anything else, even if a copy of one of them already appears in your context (that copy may be out of date):

- `README.md` — vault structure, conventions, and the monthly gardening routine
- `AGENTS.md` — agent-specific rules for classification, frontmatter, tags, naming, files that are not notes, project schedules and Excalidraw drawings
- `20 Outputs/Templates/Block.md` — the required block frontmatter template

If any of these is missing, stop and tell the user. Where `AGENTS.md` or `README.md` gives a rule that differs from this skill (for example a new output category), follow the vault's files.

Also list the current contents of `10 Knowledge/Blocks/` and `10 Knowledge/Components/` (filenames only) so you know what already exists for linking and for duplicate checks, and the project folders in `20 Outputs/Projects/`.

## Step 2: Survey the Inbox

List **every** file in `00 Inbox/`, not only `.md` files. Sort them into three kinds before reading any further:

| Kind | How to recognize it | What happens |
|---|---|---|
| **Drawing** | Name ends in `.excalidraw.md`, or the frontmatter has `excalidraw-plugin:` | Moves unchanged to `Excalidraw/` (Step 6). Never read it as a note. |
| **Other non-note file** | Any file that does not end in `.md`: `.base`, images, PDFs, code, `.canvas` | Stays in the inbox and is listed in the report. Do not move, rename or delete it. |
| **Note** | Every other `.md` file, including names like `hw3_q1.py.md` | Read it and continue below. |

### Placeholder lines

Earlier passes, by agents or by the user, sometimes leave a note-to-self in the body instead of content. Treat a line as a **placeholder** when it starts with `Needs decision:`, `TODO:`, `TBD`, or is an empty wiki link `[[]]` on its own. Placeholders are not content, and a link that appears only inside a placeholder does not count as a link.

Never write a placeholder, question or note-to-self into any note yourself. Questions for the user go into the report (Step 7).

### Groups

For each note, decide its group:

- **Stub**: after ignoring frontmatter, headings and placeholder lines, the body has no content, **and** the frontmatter link fields (`Sources`, `Similar`, `Opposite`, `Theme / Questions`, `Leads to`) are all empty. A date-named diary with no entry is a stub too. Stubs are not moved or edited; they are reported with the question their placeholder asked, if any.
- **Process**: everything else. Content in the body, a real link in the body, or a filled frontmatter link field each makes a note worth processing.

Also mark every note that contains **schedule lines**: checklist items with a `start::`, `after::` or `milestone::` inline field, for example `- [ ] Paper draft [after:: cbg2] [dur:: 20d] [id:: cbg3]`. These lines feed the vault's Gantt chart and need the protection in Step 4.

## Step 3: Classify Each Note

Assign each note to exactly one destination:

| Class | Destination | When to use |
|---|---|---|
| `diary` | `01 Daily/YYYY/MM/` | Date-named files (`YYYY-MM-DD*.md`) or notes with `tags: [diary]`. The year and month folders come from the date in the filename (or the `Time` field if the name has no date); create them if missing. |
| `block` | `10 Knowledge/Blocks/` | Single atomic concept — a term, tool, definition, claim, observation, short example, or API. Explains one thing. |
| `component` | `10 Knowledge/Components/` | Integrates multiple blocks — an overview, framework, survey section, map of related ideas, or reusable knowledge about a project or personal system. |
| `output` | `20 Outputs/[subfolder]/` | Deliverable — report, summary, proposal, essay, brief. Use the most fitting subfolder from AGENTS.md. |
| `project` (an output) | `20 Outputs/Projects/<Project>/` | Working material of one specific ongoing project: its plan, meeting notes, status, or schedule. |

**When in doubt, classify as a block.** Promote to component only if the note already links to or describes multiple distinct concepts working together.

A note that is long but still focused on a single subject is still a block.

Use the `project` class only when the note clearly belongs to one project. Match it to an existing folder in `20 Outputs/Projects/` by name, not counting `20 Outputs/Projects/Archive/`. If no folder matches, do not create one: classify the note as a `Drafts` output and say in the report which project it seems to belong to. If it belongs to an archived project (a folder under `Archive/`), never file it there: leave it in the inbox and report it under "Open questions", so the user can decide whether to revive the project.

Classify notes about code (for example homework solutions) by their content like any other note: coursework is an `Academy` output, a reusable technique is a block.

### Duplicate check (blocks and components)

Before moving a block or component, check whether the knowledge base already has a note about the **same concept under a different name**: compare against existing filenames and `aliases` ignoring case, punctuation and word order, expand or contract acronyms (`SROCC` ↔ `Spearman rank-order correlation coefficient`), and use a search tool such as `qmd` if the vault has one. If a likely duplicate exists, do not move the note. Report it under "Possible duplicates" with the existing note's name and what the inbox note would add to it, if anything.

## Step 4: Enrich Each Note Before Moving

Before any other change, remove placeholder lines from notes you are about to move (all classes, including diaries), and carry each removed question into the report.

### Schedule lines (any class)
Copy every schedule line exactly as it is: same checkbox, name, fields, order and spacing. Do not reword it, add `[[wiki links]]` inside it, or change its dates. Keep each one under a heading that names its project (the heading is the project on the Gantt chart unless the line sets `project::`). If restructuring the note would leave a line under a generic heading such as "Action items", keep the original heading for those lines or ask the user in the report. List every note with schedule lines in the report.

### Diary notes
Apart from removing placeholder lines, move diaries exactly as they are: no frontmatter changes, no new headings, no links (Step 5 does not apply to diaries).

### Blocks
Ensure the frontmatter is complete and correct. The required format follows `20 Outputs/Templates/Block.md`:

```yaml
---
Time: YYYY-MM-DD ddd
aliases: []
tags:
  - block
Sources: []
Similar: []
Opposite: []
Theme / Questions: []
Leads to: []
---
```

Rules:
- Use the existing `Time` value if present; otherwise use today's date in `YYYY-MM-DD ddd` format (e.g. `2026-05-17 Sun`). Do not include a time component.
- All fields except `Time` must be YAML lists. Use `[]` when empty, inline or block lists otherwise.
- Do not add topical tags. Only `block` belongs in `tags`.
- `Sources` holds where the content came from: URLs, or wiki links to any vault note (a diary, a meeting note, an output) that the block was taken from.
- Fill in relationship fields when you can infer them confidently from the note's content:
  - `Similar`: other blocks with closely related meaning
  - `Opposite`: blocks that contrast with this one
  - `Theme / Questions`: the broader question or theme this note contributes to
  - `Leads to`: natural follow-on concepts
  - Use `[[WikiLink]]` format for all values in these fields.
- Add a `# Title` heading if the note has no heading.
- If the body is a single sparse sentence or a bare list with no context, add a short one-paragraph explanation. Do not fabricate facts — only clarify what is clearly implied by the existing content or a source note you can cite in `Sources`.

### Components
Ensure the component has a clear structure:

```markdown
# Title

Short explanation of the integrated concept.

## Core Blocks
- [[Block One]]
- [[Block Two]]

## Explanation

Integrated understanding.

## Use Cases

Where this is useful.
```

Link to relevant existing blocks from `10 Knowledge/Blocks/` in the `## Core Blocks` section.

### Outputs
Ensure the output has a `# Title`, a `## Summary` section, and a `## Source Notes` section that links to relevant blocks and components. Outputs carry no tag.

Choose the right subfolder based on the content (AGENTS.md has the authoritative list):
- `20 Outputs/Projects/<Project>/` — material for one ongoing project (see the `project` class)
- `20 Outputs/Personal Growth/` — learning plans, reflections, personal systems
- `20 Outputs/Academy/` — academic work, course outputs, paper notes
- `20 Outputs/Books/` — book summaries, reading outputs
- `20 Outputs/Drafts/` — anything still being shaped that doesn't fit elsewhere

### Project notes
Treat them as outputs, with two differences: keep any project properties in the frontmatter as they are (`status`, `priority`, `area`, `target`, `next_action`, `review_every`, `last_reviewed`, `todoist_project`), and do not add block header fields or tags. A meeting note or plan does not need a `## Summary` section if it already starts with one; do not restructure working notes beyond adding a title and source links.

## Step 5: Add Wiki Links

For every block, component, output and project note (not diaries), scan the body text for mentions of concepts that match existing notes in `10 Knowledge/Blocks/` or `10 Knowledge/Components/`. Add `[[WikiLink]]` on the first meaningful mention of each matched concept.

Rules:
- Only link to notes that actually exist in the knowledge base.
- Do not link every occurrence — only the first meaningful mention per section.
- Do not create links for passing references or one-off phrases.
- Prefer specific notes over broad hub notes.
- For acronyms, link to the canonical expanded form if that note exists.
- Never add links inside schedule lines, code blocks, `dataviewjs` / `dataview` blocks, or frontmatter property values other than the block relationship fields and `Sources`.
- Never add links to drawings.

## Step 6: Move Each File

After enriching, move each note to its destination using `mv` via Bash. Use the original filename — do not rename unless the AGENTS.md naming rules are clearly violated (e.g., all-lowercase where a proper noun is expected).

Move each drawing unchanged to `Excalidraw/`, keeping its filename. If it clearly belongs to a note whose folder `AGENTS.md` asks to mirror (for example `Excalidraw/academy/...`), use that subfolder only when it already exists. Do not open, re-save, or reformat the drawing.

Leave other non-note files, stubs and possible duplicates where they are.

Move a diary to `01 Daily/YYYY/MM/YYYY-MM-DD.md`, for example `01 Daily/2026/07/2026-07-14.md`. If the vault still has a diary for that date directly in `01 Daily/` (an older flat layout), treat it as the existing file for the name-conflict check below.

### Name conflicts

If a file with the same name already exists at the destination, never overwrite it and never merge automatically. Leave the inbox file in place and compare the two:

- **Identical** (ignoring placeholder lines and trailing whitespace): report it as a duplicate capture that can be deleted.
- **Different**: report exactly what differs — which lines or links only the inbox copy has, and which only the filed copy has — and propose a merge, for example "add the `[[X]]` link from the inbox copy to line 1 of the filed note, then delete the inbox copy". This is common for diaries, because the same day's diary is often captured twice.

## Step 7: Report

After processing all files, print a concise report grouped by destination:

```
### Moved to 01 Daily/ (N)
- filename.md → 2026/07/

### Moved to 10 Knowledge/Blocks/ (N)
- filename.md — [one-line description of what was enriched]

### Moved to 10 Knowledge/Components/ (N)
- filename.md — [one-line description]

### Moved to 20 Outputs/... (N)
- filename.md → subfolder/

### Moved to Excalidraw/ (N)
- drawing.excalidraw.md

### Notes with schedule lines (N)
- filename.md → destination — N lines, project heading(s): ...

### Name conflicts (N)
- filename.md — identical to [path] / differs from [path]: [what differs]; proposed: [merge step]

### Possible duplicates (N)
- filename.md — same concept as [[Existing Note]]; inbox copy adds: [... / nothing]

### Stubs (N)
- filename.md — [the placeholder's question, or "empty"]; options: delete / expand / merge into [[X]]

### Left in inbox — not notes (N)
- Untitled.base — Obsidian Bases view; suggest where it belongs if obvious

### Open questions (N)
- filename.md — [question carried over from a removed placeholder, or a judgment call you made that the user should confirm]
```

Leave out empty sections. Keep the report factual and brief. The user should be able to scan it quickly and answer each item.

## Step 8: Clean Up the Inbox

After the report, list the files still remaining in `00 Inbox/` by group: stubs, duplicates and conflicts that can be deleted, conflicts that need a merge, and non-note files. Ask the user what to do with each group. Delete or merge only what the user confirms; never include a non-note file in a bulk delete — name each one and delete it only if the user confirms that specific file.

## Key Constraints

- Never invent facts. Only reorganize, link, and lightly expand what is already present.
- Never write placeholders, questions or notes-to-self into notes; they belong in the report.
- Never create topical tags. Only `diary`, `block`, and `component` are valid tags on notes. The `excalidraw` tag stays in drawings, where the plugin puts it; never add it elsewhere, and never remove it from a drawing.
- Never modify a drawing's content or a schedule line.
- Never use deep nesting beyond the established vault structure.
- Never overwrite or merge into an existing file without user confirmation.
- Preserve existing filenames unless they violate naming rules.
- Never file anything into `20 Outputs/Projects/Archive/`, and never archive or revive a project; archiving is a separate step the user asks for (see AGENTS.md).
- Do not touch notes already in `10 Knowledge/`, `20 Outputs/`, `Excalidraw/` or `scripts/` — only process `00 Inbox/`.
