// Moving-window Gantt for Obsidian (Dataview + Mermaid).
//
// Usage in a note:
//   ```dataviewjs
//   await dv.view("scripts/gantt-window", { days: 60, offset: 0 })
//   ```
//
// Options (all optional):
//   days      length of the window in days, counted from today + offset (default 60)
//   offset    move the window: 60 = start two months from now, -30 = a month back (default 0)
//   lookback  days before today + offset to include, to keep context (default 7)
//   source    Dataview source to scan, e.g. '"20 Outputs/Projects"' (default: whole vault)
//   hideDone  hide completed tasks (default false)
//   table     also list the tasks under the chart (default true)
//   title     chart title (default "Next N days")
//   order     "importance" (default): projects with a main note are listed by its
//             importance (5 first), ties and projects without one by earliest task;
//             "start": by earliest task only
//   statuses  project statuses to draw, e.g. ["active", "planned"] (default: every
//             status except "archived"). Projects without a main note are always drawn.
//
// Project main note: a note named exactly like the project (the heading above its
// tasks, or project::) whose properties include status and/or importance, e.g.
// AERONET.md with `status: active` and `importance: 4`. Its importance is shown
// after the section name as ★4.
//
// Task line format (any note):
//   - [ ] Name [start:: 2026-12-08] [due:: 2026-12-20]       start + inclusive end date
//   - [ ] Name [start:: 2026-12-08] [dur:: 10d]              start + duration (d or w)
//   - [ ] Name [after:: aero2] [dur:: 2w] [id:: aero3]       starts when task aero2 ends
//   - [ ] Name [due:: 2027-01-12] [milestone:: true]         single-date diamond
//   Extra: [crit:: true] marks a task critical; [project:: X] overrides the heading.
//   Only items with start::, after:: or milestone:: are drawn.

const opt = (typeof input === "object" && input) ? input : {};
const num = (v, d) => (v === undefined || v === null || v === "" || isNaN(Number(v))) ? d : Number(v);
const cfg = {
  days: num(opt.days, 60),
  offset: num(opt.offset, 0),
  lookback: num(opt.lookback, 7),
  source: opt.source ?? "",
  hideDone: opt.hideDone === true,
  table: opt.table !== false,
  order: opt.order === "start" ? "start" : "importance",
  statuses: Array.isArray(opt.statuses) ? opt.statuses.map(s => String(s).toLowerCase()) : null,
};

// ---- whole-day helpers (timezone-safe: everything is a UTC day number) ----
const DAY = 86400000;
const pad = n => String(n).padStart(2, "0");
const fromYMD = (y, m, d) => Math.round(Date.UTC(y, m - 1, d) / DAY);
const toDay = v => {
  if (v === undefined || v === null || v === "") return null;
  if (typeof v.toJSDate === "function") {           // Dataview / Luxon DateTime
    const d = v.toJSDate();
    return fromYMD(d.getFullYear(), d.getMonth() + 1, d.getDate());
  }
  if (v instanceof Date) return fromYMD(v.getFullYear(), v.getMonth() + 1, v.getDate());
  const m = String(v).match(/(\d{4})-(\d{1,2})-(\d{1,2})/);
  return m ? fromYMD(+m[1], +m[2], +m[3]) : null;
};
const ymd = n => {
  const d = new Date(n * DAY);
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
};
const toDays = v => {
  if (v === undefined || v === null || v === "") return null;
  if (typeof v === "number") return Math.round(v);
  if (typeof v.as === "function") return Math.round(v.as("days"));   // Luxon Duration
  const m = String(v).trim().match(/^(\d+(?:\.\d+)?)\s*(d|days?|w|wks?|weeks?)?$/i);
  if (!m) return null;
  const n = Number(m[1]);
  return Math.round((m[2] || "d").toLowerCase().startsWith("w") ? n * 7 : n);
};
const truthy = v => v === true || String(v).toLowerCase() === "true";
// Mermaid breaks on : ; # in labels, so strip inline fields and those characters.
const clean = s => String(s ?? "")
  .replace(/\[[^\[\]]*?::[^\[\]]*?\]/g, "")
  .replace(/\([^()]*?::[^()]*?\)/g, "")
  .replace(/\[\[(?:[^\]|]*\/)?([^\]|]*?)(?:\.md)?(?:\|([^\]]*))?\]\]/g, (_, a, b) => b || a)
  .replace(/[:;#]/g, " ")
  .replace(/\s+/g, " ")
  .trim();

// ---- window ----
const now = new Date();
const today = fromYMD(now.getFullYear(), now.getMonth() + 1, now.getDate());
const anchor = today + cfg.offset;
const winStart = anchor - cfg.lookback;
const winEnd = anchor + cfg.days;            // exclusive

// ---- collect + resolve tasks ----
const tasks = dv.pages(cfg.source).file.tasks.array()
  .filter(t => t.start || t.after || t.milestone);

const byId = new Map();
const items = tasks.map((t, i) => {
  const it = {
    t,
    key: `t${i}`,
    name: clean(t.text) || "(untitled)",
    project: clean(t.project) || clean(t.section?.subpath) ||
      String(t.path).split("/").pop().replace(/\.md$/, ""),
    id: t.id != null ? String(t.id).trim() : null,
    milestone: truthy(t.milestone),
    crit: truthy(t.crit),
    done: t.completed === true,
  };
  if (it.id) byId.set(it.id, it);
  return it;
});

const resolve = (it, stack = new Set()) => {
  if (it.resolved) return it;
  if (stack.has(it)) { it.error = "circular after::"; return it; }
  stack.add(it);
  const t = it.t;
  let start = toDay(t.start);
  if (t.after != null && t.after !== "") {
    const refs = String(t.after).split(/[,\s]+/).filter(Boolean);
    const deps = refs.map(r => byId.get(r));
    const missing = refs.filter((r, k) => !deps[k]);
    if (missing.length) it.error = `unknown after:: ${missing.join(", ")}`;
    const ends = deps.filter(Boolean).map(d => resolve(d, stack))
      .filter(d => !d.error && d.end != null).map(d => d.end);
    if (ends.length) start = Math.max(start ?? -Infinity, ...ends);
  }
  const due = toDay(t.due);
  if (it.milestone) {
    start = due ?? start;
    it.end = start;
  } else if (start != null) {
    it.end = due != null ? due + 1 : start + (toDays(t.dur) ?? 1);
  }
  it.start = start;
  if (!it.error && start == null) it.error = "no start date";
  if (!it.error && it.end < it.start) it.error = "due:: is before start";
  if (!it.error && !it.milestone && it.end === it.start) it.error = "zero length";
  stack.delete(it);
  it.resolved = true;
  return it;
};
items.forEach(it => resolve(it));

// ---- project main notes (status, importance) ----
const projInfo = new Map();
const infoFor = name => {
  if (!projInfo.has(name)) {
    const p = dv.page(name);
    const has = p && (p.status != null || p.importance != null);
    projInfo.set(name, has ? {
      status: p.status != null && p.status !== "" ? String(p.status).toLowerCase() : null,
      importance: num(p.importance, null),
    } : null);
  }
  return projInfo.get(name);
};
const showProject = name => {
  const info = infoFor(name);
  if (!info || !info.status) return true;
  return cfg.statuses ? cfg.statuses.includes(info.status) : info.status !== "archived";
};

const problems = items.filter(it => it.error);
const ok = items.filter(it => !it.error && !(cfg.hideDone && it.done) && showProject(it.project));
const inWindow = ok.filter(it => it.milestone
  ? it.start >= winStart && it.start < winEnd
  : it.start < winEnd && it.end > winStart);

// ---- status ----
for (const it of inWindow) {
  const lastDay = it.milestone ? it.start : it.end - 1;
  it.overdue = !it.done && lastDay < today;
  it.active = !it.done && !it.overdue && it.start <= today && today <= lastDay;
  it.status = it.done ? "done" : it.overdue ? "overdue" : it.active ? "in progress" : "planned";
}

// ---- mermaid ----
const span = winEnd - winStart;
const tick = span <= 100 ? "1week" : span <= 200 ? "2week" : "1month";
const axis = span <= 200 ? "%m/%d" : "%Y-%m";
const title = clean(opt.title) || (cfg.offset === 0
  ? `Next ${cfg.days} days`
  : `${cfg.days} days starting ${ymd(anchor)} (${cfg.offset > 0 ? "+" : ""}${cfg.offset}d)`);

const lines = [
  "gantt",
  `  title ${title}`,
  "  dateFormat YYYY-MM-DD",
  `  axisFormat ${axis}`,
  `  tickInterval ${tick}`,
  today >= winStart && today < winEnd
    ? "  todayMarker stroke-width:2px,stroke:#e03131,opacity:0.8"
    : "  todayMarker off",
  "  section Window",
  `  Window ${ymd(winStart).slice(5)} to ${ymd(winEnd - 1).slice(5)} :done, win, ${ymd(winStart)}, ${ymd(winEnd)}`,
];

const projects = new Map();
for (const it of [...inWindow].sort((a, b) => a.start - b.start)) {
  if (!projects.has(it.project)) projects.set(it.project, []);
  projects.get(it.project).push(it);
}
const sections = [...projects.entries()];   // already in order of earliest task
if (cfg.order === "importance") {
  const imp = name => infoFor(name)?.importance ?? 0;   // no main note or no importance: last
  sections.sort((a, b) => imp(b[0]) - imp(a[0]));   // stable: ties keep start order
}
for (const [project, list] of sections) {
  const importance = infoFor(project)?.importance;
  lines.push(`  section ${project}${importance != null ? ` ★${importance}` : ""}`);
  for (const it of list) {
    const tags = [];
    if (it.milestone) tags.push("milestone");
    if (it.done) tags.push("done");
    else if (it.active) tags.push("active");
    if (!it.done && (it.crit || it.overdue)) tags.push("crit");
    // a label that starts with a date confuses the Mermaid lexer
    const label = (it.overdue ? "⚠ " : /^\d{4}-\d/.test(it.name) ? "▸ " : "") + it.name;
    const s = Math.max(it.start, winStart);
    const tail = it.milestone ? `${ymd(it.start)}, 0d` : `${ymd(s)}, ${ymd(Math.min(it.end, winEnd))}`;
    lines.push(`  ${label} :${tags.map(x => x + ", ").join("")}${it.key}, ${tail}`);
  }
}

dv.paragraph("```mermaid\n" + lines.join("\n") + "\n```");

if (!inWindow.length) dv.paragraph("*No scheduled tasks in this window.*");

if (cfg.table && inWindow.length) {
  const rows = [...inWindow]
    .sort((a, b) => a.start - b.start)
    .map(it => [
      it.project,
      it.t.link ?? dv.fileLink(it.t.path),
      it.name,
      ymd(it.start),
      it.milestone ? "—" : ymd(it.end - 1),
      it.status + (it.crit && !it.done ? " · critical" : ""),
    ]);
  dv.table(["Project", "Where", "Task", "Start", "End", "Status"], rows);
}

if (problems.length) {
  dv.paragraph("**Tasks not drawn:**\n" + problems
    .map(it => `- ${it.name} (${it.project}): ${it.error}`).join("\n"));
}
