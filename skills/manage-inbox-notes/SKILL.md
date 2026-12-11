---
name: manage-inbox-notes
description: Process and distribute everything in the Obsidian vault's 00 Inbox/ folder. Reads vault rules from README.md and AGENTS.md, then classifies each inbox note (diary, block, component, or output, including project notes), enriches it with proper frontmatter and wiki links to related existing notes, and moves it to the correct vault location. Excalidraw drawings move unchanged to Excalidraw/, project schedule lines are preserved verbatim, and other non-note files are left in place and reported. Invoke this skill whenever the user asks to process, manage, triage, clean up, or distribute inbox notes — or whenever they want to push captures into the knowledge base.
---

# manage-inbox-notes

Process every file in `00 Inbox/` and distribute it into the correct vault location, following the vault's own rules. Only plain Markdown notes are classified and enriched; drawings and other files are handled separately so they are never damaged.

## Step 1: Orient

Read these three files from the vault root before doing anything else:

- `README.md` — vault structure, conventions, and the monthly gardening routine
- `AGENTS.md` — agent-specific rules for classification, frontmatter, tags, naming, files that are not notes, project schedules and Excalidraw drawings
- `20 Outputs/Templates/Block.md` — the required block frontmatter template

If any of these is missing, stop and tell the user. Where `AGENTS.md` or `README.md` gives a rule that differs from this skill (for example a new output category), follow the vault's files.

Also list the current contents of `10 Knowledge/Blocks/` and `10 Knowledge/Components/` (filenames only) so you know what already exists for linking, and the project folders in `20 Outputs/Projects/`.

## Step 2: Survey the Inbox

List **every** file in `00 Inbox/`, not only `.md` files. Sort them into three kinds before reading any further:

| Kind | How to recognize it | What happens |
|---|---|---|
| **Drawing** | Name ends in `.excalidraw.md`, or the frontmatter has `excalidraw-plugin:` | Moves unchanged to `Excalidraw/` (Step 6). Never read it as a note. |
| **Other non-note file** | Any file that does not end in `.md`: `.base`, images, PDFs, code, `.canvas` | Stays in the inbox and is listed in the report. Do not move, rename or delete it. |
| **Note** | Every other `.md` file | Read it and continue below. |

For each note, build a working list with its content and a preliminary classification, and put it in one of these groups:

- **Process**: has body content, or has reference links in frontmatter (`Sources` URLs, `Theme / Questions` wiki links, `Similar`, `Leads to`, etc.) even if the body is empty — these belong in the knowledge base.
- **Skip and flag**: body is empty AND all frontmatter link fields are empty lists — no content and no references. List them in the final report.
- **Conflict check**: before moving any file, verify no file with the same name exists at the destination.

Also mark every note that contains **schedule lines**: checklist items with a `start::`, `after::` or `milestone::` inline field, for example `- [ ] Paper draft [after:: cbg2] [dur:: 20d] [id:: cbg3]`. These lines feed the vault's Gantt chart and need the protection in Step 4.

## Step 3: Classify Each Note

Assign each note to exactly one destination:

| Class | Destination | When to use |
|---|---|---|
| `diary` | `01 Daily/` | Date-named files (`YYYY-MM-DD*.md`) or notes with `tags: [diary]` |
| `block` | `10 Knowledge/Blocks/` | Single atomic concept — a term, tool, definition, claim, observation, short example, or API. Explains one thing. |
| `component` | `10 Knowledge/Components/` | Integrates multiple blocks — an overview, framework, survey section, map of related ideas, or reusable knowledge about a project or personal system. |
| `output` | `20 Outputs/[subfolder]/` | Deliverable — report, summary, proposal, essay, brief. Use the most fitting subfolder from AGENTS.md. |
| `project` (an output) | `20 Outputs/Projects/<Project>/` | Working material of one specific ongoing project: its plan, meeting notes, status, or schedule. |

**When in doubt, classify as a block.** Promote to component only if the note already links to or describes multiple distinct concepts working together.

A note that is long but still focused on a single subject is still a block.

Use the `project` class only when the note clearly belongs to one project. Match it to an existing folder in `20 Outputs/Projects/` by name. If no folder matches, do not create one: classify the note as a `Drafts` output and say in the report which project it seems to belong to.

## Step 4: Enrich Each Note Before Moving

### Schedule lines (any class)
Copy every schedule line exactly as it is: same checkbox, name, fields, order and spacing. Do not reword it, add `[[wiki links]]` inside it, or change its dates. Keep each one under a heading that names its project (the heading is the project on the Gantt chart unless the line sets `project::`). If restructuring the note would leave a line under a generic heading such as "Action items", keep the original heading for those lines or ask the user. List every note with schedule lines in the report.

### Diary notes
No changes needed. Move as-is.

### Blocks
Ensure the frontmatter is complete and correct. The required format is:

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
- Fill in relationship fields when you can infer them confidently from the note's content:
  - `Similar`: other blocks with closely related meaning
  - `Opposite`: blocks that contrast with this one
  - `Theme / Questions`: the broader question or theme this note contributes to
  - `Leads to`: natural follow-on concepts
  - Use `[[WikiLink]]` format for all values in these fields.
- Add a `# Title` heading if the note has no heading.
- If the body is a single sparse sentence or a bare list with no context, add a short one-paragraph explanation. Do not fabricate facts — only clarify what is clearly implied by the existing content.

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

For every note (all classes), scan the body text for mentions of concepts that match existing notes in `10 Knowledge/Blocks/` or `10 Knowledge/Components/`. Add `[[WikiLink]]` on the first meaningful mention of each matched concept.

Rules:
- Only link to notes that actually exist in the knowledge base.
- Do not link every occurrence — only the first meaningful mention per section.
- Do not create links for passing references or one-off phrases.
- Prefer specific notes over broad hub notes.
- For acronyms, link to the canonical expanded form if that note exists.
- Never add links inside schedule lines, code blocks, `dataviewjs` / `dataview` blocks, or frontmatter property values other than the block relationship fields.
- Never add links to drawings.

## Step 6: Move Each File

After enriching, move each note to its destination using `mv` via Bash. Use the original filename — do not rename unless the AGENTS.md naming rules are clearly violated (e.g., all-lowercase where a proper noun is expected).

Move each drawing unchanged to `Excalidraw/`, keeping its filename. If it clearly belongs to a note whose folder `AGENTS.md` asks to mirror (for example `Excalidraw/academy/...`), use that subfolder only when it already exists. Do not open, re-save, or reformat the drawing.

Leave other non-note files where they are.

If a file with the same name already exists at the destination, do not overwrite — flag it in the report and leave the inbox file in place.

## Step 7: Report

After processing all files, print a concise report grouped by destination:

```
### Moved to 01 Daily/ (N)
- filename.md

### Moved to 10 Knowledge/Blocks/ (N)
- filename.md — [one-line description of what was enriched]
- ...

### Moved to 10 Knowledge/Components/ (N)
- filename.md — [one-line description]

### Moved to 20 Outputs/... (N)
- filename.md → subfolder/

### Moved to Excalidraw/ (N)
- drawing.excalidraw.md

### Notes with schedule lines (N)
- filename.md → destination — N lines, project heading(s): ...

### Left in inbox — not notes (N)
- Untitled.base — Obsidian Bases view; suggest where it belongs if obvious

### Skipped — empty stubs (N)
- filename.md

### Skipped — destination conflict (N)
- filename.md — already exists at [path]
```

Keep the report factual and brief. The user should be able to scan it quickly.

## Step 8: Clean Up the Inbox

After the report, list the files still remaining in `00 Inbox/` in two groups: empty stub notes, and non-note files. Ask the user whether to delete the empty stubs. Never include a non-note file in a bulk delete: name each one, and delete it only if the user confirms that specific file.

## Key Constraints

- Never invent facts. Only reorganize, link, and lightly expand what is already present.
- Never create topical tags. Only `diary`, `block`, and `component` are valid tags on notes. The `excalidraw` tag stays in drawings, where the plugin puts it; never add it elsewhere, and never remove it from a drawing.
- Never modify a drawing's content or a schedule line.
- Never use deep nesting beyond the established vault structure.
- Never overwrite an existing file without user confirmation.
- Preserve existing filenames unless they violate naming rules.
- Do not touch notes already in `10 Knowledge/`, `20 Outputs/`, `Excalidraw/` or `scripts/` — only process `00 Inbox/`.
