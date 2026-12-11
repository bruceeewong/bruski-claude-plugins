# Project Schedule

## Summary

A Gantt dashboard that moves with time. The tasks live in [[Schedule Tasks]], or anywhere in the vault as checklist items with `start::` / `after::` / `milestone::` fields. Each block below draws one time window, counted from today.

- To look further ahead, change `offset`. For example, `offset: 60` starts the window two months from now.
- To zoom in or out, change `days`.
- The red line marks today. Overdue tasks turn red and get a ⚠.

> Needs Dataview's **Enable JavaScript Queries** setting (Settings → Dataview).

## Next 8 Weeks

```dataviewjs
await dv.view("scripts/gantt-window", { days: 56 })
```

## Two Months Out

```dataviewjs
await dv.view("scripts/gantt-window", { offset: 60, days: 60, lookback: 0, table: false })
```

## Quarter Overview

```dataviewjs
await dv.view("scripts/gantt-window", { days: 90, lookback: 0, hideDone: true, table: false })
```

## Task Format

```markdown
- [ ] Name [start:: 2026-12-08] [due:: 2026-12-20]       start + end date (inclusive)
- [ ] Name [start:: 2026-12-08] [dur:: 10d]              start + duration (d or w)
- [ ] Name [after:: aero2] [dur:: 2w] [id:: aero3]       starts when aero2 ends
- [ ] Name [due:: 2027-01-12] [milestone:: true]         single-date diamond
- [x] ...                                                checked = done (grey)
```

Optional fields: `[crit:: true]` marks a task critical (red). `[project:: Name]` overrides the heading the task sits under.

View options for `dv.view(...)`: `days`, `offset`, `lookback` (days of the past to show, default 7), `source` (e.g. `'"20 Outputs/Projects"'`), `hideDone`, `table`, `title`. The script is `scripts/gantt-window.js`.

## Source Notes
- [[Schedule Tasks]]
- [[AERONET Meeting]]
