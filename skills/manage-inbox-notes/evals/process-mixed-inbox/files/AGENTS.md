# Agent Instructions

Obsidian knowledge vault. Atomic notes go in `10 Knowledge/Blocks/`, integrated notes in `10 Knowledge/Components/`, deliverables in `20 Outputs/`.

Output categories: `20 Outputs/Academy/`, `20 Outputs/Drafts/`, `20 Outputs/Personal Growth/`, and `20 Outputs/Projects/<Project>/` (one folder per ongoing project). Finished projects live in `20 Outputs/Projects/Archive/<Project>/`; never file new notes there.

Use `00 Inbox/` for unprocessed captures. Daily notes are filed as `01 Daily/YYYY/MM/YYYY-MM-DD.md`; create missing year and month folders. Link to daily notes by name only.

New blocks use `20 Outputs/Templates/Block.md`. Except for `Time`, all block header fields are YAML lists.

## Tags
Only `diary`, `block` and `component`. The `excalidraw` tag is allowed only in `*.excalidraw.md` drawings, where the plugin writes it. Outputs and project notes carry no tag.

## Files That Are Not Notes
`*.excalidraw.md` drawings, `*.base` views, images and code are not classified. Drawings live in `Excalidraw/`. Never delete one of these files without naming it to the user first.

## Project Schedules
Checklist lines with `start::`, `after::` or `milestone::` fields feed the Gantt chart. Never reword, link or reformat them; keep them under a heading that names their project.

## Excalidraw Diagrams
Never add frontmatter, links or headings to a drawing. A drawing found elsewhere moves unchanged to `Excalidraw/`.
