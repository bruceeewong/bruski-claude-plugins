#!/usr/bin/env python3
"""Read, check and shift the vault's Gantt schedule.

Schedule items are Markdown checklist lines anywhere in the vault that carry a
Dataview inline field start::, after:: or milestone::. Date logic mirrors
scripts/gantt-window.js (the Dataview view that draws the chart), so what this
prints is what the chart shows.

Commands
  list      [--from D] [--to D] [--days N] [--offset N] [--project P]
            [--status S] [--include-done] [--json]
  check     problems that keep tasks off the chart or confuse Mermaid
  downstream ID              every task that moves when ID moves
  shift TARGET DAYS [--apply] [--include-done]
            TARGET is a task id, or project:NAME for a whole project.
            DAYS may be negative. Without --apply only prints the plan.
  extend ID DAYS [--apply]  make a task longer (or shorter, if negative)
  ids       list ids in use (handy before adding a task)

Options valid for every command: --vault PATH (default: the nearest folder above
the current directory that holds .obsidian, else $OBSIDIAN_VAULT), --today
YYYY-MM-DD (default: the system date).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from dataclasses import dataclass, field

SKIP_DIRS = {".obsidian", ".trash", ".git", ".claude", "node_modules"}
CHECK_RE = re.compile(r"^(\s*[-*+]\s+\[)(.)(\]\s+)(.*)$")
FIELD_RE = re.compile(r"[\[(]\s*([A-Za-z][\w\- ]*?)\s*::\s*([^\])]*?)\s*[\])]")
DATE_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
HEAD_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")


def to_date(v):
    if not v:
        return None
    m = DATE_RE.search(str(v))
    return dt.date(int(m[1]), int(m[2]), int(m[3])) if m else None


def to_days(v):
    if v in (None, ""):
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(d|days?|w|wks?|weeks?)?", str(v).strip(), re.I)
    if not m:
        return None
    n = float(m[1])
    return round(n * 7 if (m[2] or "d").lower().startswith("w") else n)


def truthy(v):
    return str(v).strip().lower() == "true"


def clean(s):
    s = re.sub(r"\[[^\[\]]*?::[^\[\]]*?\]", "", s or "")
    s = re.sub(r"\([^()]*?::[^()]*?\)", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*/)?([^\]|]*?)(?:\.md)?(?:\|([^\]]*))?\]\]",
               lambda m: m[2] or m[1], s)
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class Task:
    path: str           # vault-relative
    line: int           # 1-based
    raw: str
    done: bool
    name: str
    project: str
    fields: dict
    id: str | None = None
    milestone: bool = False
    crit: bool = False
    start: dt.date | None = None
    end: dt.date | None = None      # exclusive, like Mermaid
    error: str | None = None
    deps: list = field(default_factory=list)

    @property
    def last_day(self):
        if self.start is None:
            return None
        return self.start if self.milestone else self.end - dt.timedelta(days=1)

    def status(self, today):
        if self.error:
            return "error"
        if self.done:
            return "done"
        if self.last_day < today:
            return "overdue"
        if self.start <= today <= self.last_day:
            return "in progress"
        return "planned"

    def as_dict(self, today):
        return {
            "id": self.id, "name": self.name, "project": self.project,
            "start": str(self.start) if self.start else None,
            "end": str(self.last_day) if self.start else None,
            "milestone": self.milestone, "crit": self.crit,
            "status": self.status(today), "error": self.error,
            "after": self.deps, "todoist": self.fields.get("todoist"),
            "file": self.path, "line": self.line,
        }


def find_vault(start):
    d = os.path.abspath(start)
    while True:
        if os.path.isdir(os.path.join(d, ".obsidian")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def scan(vault):
    tasks = []
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.startswith("."))
        for fn in sorted(files):
            if not fn.endswith(".md"):
                continue
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, vault)
            try:
                lines = open(full, encoding="utf-8").read().split("\n")
            except (UnicodeDecodeError, OSError):
                continue
            header, in_code = None, False
            for i, line in enumerate(lines, 1):
                if FENCE_RE.match(line):
                    in_code = not in_code
                    continue
                if in_code:
                    continue
                h = HEAD_RE.match(line)
                if h:
                    header = h[2]
                    continue
                m = CHECK_RE.match(line)
                if not m:
                    continue
                fields = {k.strip().lower(): v.strip() for k, v in FIELD_RE.findall(m[4])}
                if not ({"start", "after", "milestone"} & fields.keys()):
                    continue
                t = Task(path=rel, line=i, raw=line, done=m[2] in "xX", name=clean(m[4]) or "(untitled)",
                         project=clean(fields.get("project")) or header or fn[:-3], fields=fields)
                t.id = fields.get("id") or None
                t.milestone = truthy(fields.get("milestone"))
                t.crit = truthy(fields.get("crit"))
                t.deps = [x for x in re.split(r"[,\s]+", fields.get("after", "")) if x]
                tasks.append(t)
    return tasks


def resolve(tasks):
    by_id = {}
    for t in tasks:
        if t.id:
            by_id.setdefault(t.id, t)
    state = {}

    def go(t):
        if state.get(id(t)) == "done":
            return
        if state.get(id(t)) == "busy":
            t.error = "circular after::"
            return
        state[id(t)] = "busy"
        start = to_date(t.fields.get("start"))
        if t.deps:
            missing = [d for d in t.deps if d not in by_id]
            if missing:
                t.error = "unknown after:: " + ", ".join(missing)
            ends = []
            for d in t.deps:
                if d in by_id:
                    dep = by_id[d]
                    go(dep)
                    if not dep.error and dep.end is not None:
                        ends.append(dep.end)
            if ends:
                start = max([start] + ends) if start else max(ends)
        due = to_date(t.fields.get("due"))
        if t.milestone:
            start = due or start
            t.end = start
        elif start:
            t.end = due + dt.timedelta(days=1) if due else start + dt.timedelta(days=to_days(t.fields.get("dur")) or 1)
        t.start = start
        if not t.error and start is None:
            t.error = "no start date"
        if not t.error and t.end < t.start:
            t.error = "due:: is before start"
        if not t.error and not t.milestone and t.end == t.start:
            t.error = "zero length"
        state[id(t)] = "done"

    for t in tasks:
        go(t)
    return by_id


def load(vault):
    tasks = scan(vault)
    by_id = resolve(tasks)
    return tasks, by_id


def table(rows, today):
    out = []
    for t in rows:
        d = t.as_dict(today)
        when = d["start"] if t.milestone else f"{d['start']} → {d['end']}"
        flag = " · critical" if t.crit and not t.done else ""
        out.append(f"- [{d['project']}] {d['name']} ({d['id'] or 'no id'}): {when} · {d['status']}{flag}"
                   f"  ⟨{d['file']}:{d['line']}⟩")
    return "\n".join(out) or "(nothing)"


def cmd_list(a, tasks, today):
    lo = to_date(a.frm) if a.frm else today + dt.timedelta(days=a.offset)
    hi = to_date(a.to) if a.to else lo + dt.timedelta(days=a.days)
    rows = []
    for t in tasks:
        if t.error or (t.done and not a.include_done):
            continue
        if a.project and a.project.lower() not in t.project.lower():
            continue
        if a.status and t.status(today) != a.status:
            continue
        overlaps = (lo <= t.start <= hi) if t.milestone else (t.start <= hi and t.last_day >= lo)
        if overlaps or (t.status(today) == "overdue" and not a.frm):
            rows.append(t)
    rows.sort(key=lambda t: (t.start, t.project))
    if a.json:
        print(json.dumps({"today": str(today), "from": str(lo), "to": str(hi),
                          "tasks": [t.as_dict(today) for t in rows]}, ensure_ascii=False, indent=1))
    else:
        print(f"today {today} · window {lo} → {hi} (overdue items always included)")
        print(table(rows, today))


def cmd_check(a, tasks, today):
    problems = []
    seen = {}
    for t in tasks:
        if t.id:
            if t.id in seen:
                problems.append(f"duplicate id {t.id}: {t.path}:{t.line} and {seen[t.id]}")
            seen.setdefault(t.id, f"{t.path}:{t.line}")
        if t.error:
            problems.append(f"{t.error}: {t.name} ⟨{t.path}:{t.line}⟩")
        if re.match(r"\d{4}-\d", t.name):
            problems.append(f"name starts with a date (the chart prefixes ▸): {t.name} ⟨{t.path}:{t.line}⟩")
        if "dur" in t.fields and to_days(t.fields["dur"]) is None:
            problems.append(f"unreadable dur:: {t.fields['dur']!r} (use 10d or 2w): {t.name} ⟨{t.path}:{t.line}⟩")
        if "dur" in t.fields and "due" in t.fields and not t.milestone:
            problems.append(f"both due:: and dur:: (due wins): {t.name} ⟨{t.path}:{t.line}⟩")
        if not t.done and not t.error and t.status(today) == "overdue":
            problems.append(f"overdue since {t.last_day}: {t.name} ⟨{t.path}:{t.line}⟩")
    print("\n".join(problems) if problems else f"OK: {len(tasks)} schedule items, no problems")


def dependents(by_id, tasks, root_ids):
    out, frontier = [], set(root_ids)
    while frontier:
        nxt = set()
        for t in tasks:
            if t.id not in root_ids and t not in out and frontier & set(t.deps):
                out.append(t)
                if t.id:
                    nxt.add(t.id)
        root_ids = root_ids | nxt
        frontier = nxt
    return out


def cmd_downstream(a, tasks, by_id, today):
    if a.id not in by_id:
        sys.exit(f"no task with id {a.id}")
    rows = dependents(by_id, tasks, {a.id})
    print(f"{len(rows)} task(s) move when {a.id} moves:")
    print(table(rows, today))


def set_field(line, key, value):
    pat = re.compile(r"([\[(]\s*" + re.escape(key) + r"\s*::\s*)([^\])]*?)(\s*[\])])", re.I)
    if pat.search(line):
        return pat.sub(lambda m: m[1] + value + m[3], line, count=1)
    return line.rstrip() + f" [{key}:: {value}]"


def cmd_shift(a, vault, tasks, by_id, today):
    if a.target.startswith("project:"):
        name = a.target[len("project:"):].strip().lower()
        targets = [t for t in tasks if t.project.lower() == name]
    else:
        targets = [by_id[a.target]] if a.target in by_id else []
    if not targets:
        sys.exit(f"nothing matches {a.target}")
    if not a.include_done:
        targets = [t for t in targets if not t.done]
    delta = dt.timedelta(days=a.days)
    target_ids = {t.id for t in targets if t.id}
    edits, notes = {}, []
    for t in targets:
        if t.error:
            notes.append(f"skipped (has error: {t.error}): {t.name}")
            continue
        new = t.raw
        has_start, has_due = "start" in t.fields, "due" in t.fields
        if has_start:
            new = set_field(new, "start", str(to_date(t.fields["start"]) + delta))
        if has_due:
            new = set_field(new, "due", str(to_date(t.fields["due"]) + delta))
        if not has_start and not (t.milestone and has_due):
            # dated only through after::. It moves by itself when its deps are shifted too.
            if set(t.deps) <= target_ids:
                pass
            elif a.days > 0:
                new = set_field(new, "start", str(t.start + delta))
                notes.append(f"added start:: to hold {t.name} later than its dependency")
            else:
                notes.append(f"cannot pull {t.name} earlier than its dependency "
                             f"({', '.join(t.deps)}); shift that instead")
        if new != t.raw:
            edits[(t.path, t.line)] = new
    simulate_and_write(a, vault, tasks, edits, notes, f"shift {a.target} by {a.days:+d} day(s)")


def cmd_extend(a, vault, tasks, by_id, today):
    t = by_id.get(a.id)
    if not t:
        sys.exit(f"no task with id {a.id}")
    if t.milestone:
        sys.exit("milestones have no length; use shift")
    if t.error:
        sys.exit(f"task has an error: {t.error}")
    if "due" in t.fields:
        new = set_field(t.raw, "due", str(to_date(t.fields["due"]) + dt.timedelta(days=a.days)))
    else:
        length = (t.end - t.start).days + a.days
        if length < 1:
            sys.exit("that would leave the task with no length")
        new = set_field(t.raw, "dur", f"{length}d")
    simulate_and_write(a, vault, tasks, {(t.path, t.line): new}, [],
                       f"extend {a.id} by {a.days:+d} day(s)")


def simulate_and_write(a, vault, tasks, edits, notes, label):
    before = {(t.path, t.line): (t.start, t.last_day) for t in tasks}
    for t in tasks:
        if (t.path, t.line) in edits:
            m = CHECK_RE.match(edits[(t.path, t.line)])
            t.fields = {k.strip().lower(): v.strip() for k, v in FIELD_RE.findall(m[4])}
        t.start = t.end = t.error = None
    resolve(tasks)
    moved = [t for t in tasks if before[(t.path, t.line)] != (t.start, t.last_day)]
    print(f"{'APPLIED' if a.apply else 'DRY RUN'}: {label}")
    for t in moved:
        b0, b1 = before[(t.path, t.line)]
        span = (lambda s, e: str(s)) if t.milestone else (lambda s, e: f"{s} → {e}")
        print(f"- [{t.project}] {t.name} ({t.id or 'no id'}): {span(b0, b1)}  ⇒  {span(t.start, t.last_day)}")
    for n in notes:
        print("note:", n)
    broken = [t for t in tasks if t.error]
    for t in broken:
        print(f"warning: {t.name}: {t.error}")
    if not moved:
        print("(no dates changed)")
    if a.apply and edits:
        files = {}
        for (path, line), new in edits.items():
            files.setdefault(path, []).append((line, new))
        for path, changes in files.items():
            full = os.path.join(vault, path)
            lines = open(full, encoding="utf-8").read().split("\n")
            for line, new in changes:
                lines[line - 1] = new
            open(full, "w", encoding="utf-8").write("\n".join(lines))
        print(f"wrote {len(edits)} line(s) in {len(files)} file(s)")


def cmd_ids(tasks):
    for t in sorted((t for t in tasks if t.id), key=lambda t: t.id):
        print(f"{t.id}\t[{t.project}] {t.name}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--vault")
    p.add_argument("--today")
    sub = p.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("list")
    l.add_argument("--from", dest="frm")
    l.add_argument("--to")
    l.add_argument("--days", type=int, default=14)
    l.add_argument("--offset", type=int, default=0)
    l.add_argument("--project")
    l.add_argument("--status", choices=["planned", "in progress", "overdue", "done"])
    l.add_argument("--include-done", action="store_true")
    l.add_argument("--json", action="store_true")
    sub.add_parser("check")
    d = sub.add_parser("downstream")
    d.add_argument("id")
    s = sub.add_parser("shift")
    s.add_argument("target")
    s.add_argument("days", type=int)
    s.add_argument("--apply", action="store_true")
    s.add_argument("--include-done", action="store_true")
    e = sub.add_parser("extend")
    e.add_argument("id")
    e.add_argument("days", type=int)
    e.add_argument("--apply", action="store_true")
    sub.add_parser("ids")
    a = p.parse_args()

    vault = (a.vault or find_vault(os.getcwd())
             or (os.environ.get("OBSIDIAN_VAULT") if os.path.isdir(os.path.join(os.environ.get("OBSIDIAN_VAULT", "/nonexistent"), ".obsidian")) else None))
    if not vault:
        sys.exit("no vault found: run inside the vault, set OBSIDIAN_VAULT, or pass --vault")
    today = to_date(a.today) if a.today else dt.date.today()
    tasks, by_id = load(vault)
    if a.cmd == "list":
        if a.status == "done":
            a.include_done = True
        cmd_list(a, tasks, today)
    elif a.cmd == "check":
        cmd_check(a, tasks, today)
    elif a.cmd == "downstream":
        cmd_downstream(a, tasks, by_id, today)
    elif a.cmd == "shift":
        cmd_shift(a, vault, tasks, by_id, today)
    elif a.cmd == "extend":
        cmd_extend(a, vault, tasks, by_id, today)
    elif a.cmd == "ids":
        cmd_ids(tasks)


if __name__ == "__main__":
    main()
