#!/usr/bin/env python3
"""Keep this device's agent skills in sync with a shared Git checkout.

  setup     record this device's checkout, agents, groups and OpenClaw profiles,
            then run a first sync
  sync      fast-forward the checkout from its upstream and install updates
  status    compare checkout, upstream, recorded installs and installed content
  schedule  generate (and optionally activate) a launchd/systemd periodic sync

Configuration: $XDG_CONFIG_HOME/bruski-skills/config.json (default ~/.config).
State, lock and logs: $XDG_STATE_HOME/bruski-skills/ (default ~/.local/state).
Exit codes: 0 ok; 1 error (Git, offline, dirty/diverged checkout, config, lock);
2 refused to protect local content (conflicts, symlinks, unsafe catalog);
3 (status only) updates are available.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import subprocess
import sys
from typing import Dict, List, Optional

import bruski_skills as bs

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).resolve()
CONFIG_FORMAT = 1
AGENTS = ('codex', 'claude', 'openclaw')
PROFILE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]*$')
LAUNCHD_LABEL = 'com.bruski-skills.sync'
SYSTEMD_UNIT = 'bruski-skill-sync'
LOG_LIMIT = 1_000_000
# Status exit codes from least to most severe; conflicts outrank pending updates,
# and a failed requested fetch outranks both.
SEVERITY = {'ok': 0, 'updates': 3, 'conflict': 2}
SEVERITY_RANK = [0, 3, 2, 1]


# --------------------------------------------------------------------------
# Locations, configuration and state

def home() -> Path:
    return Path.home()


def xdg(var: str, default: str) -> Path:
    value = os.environ.get(var)
    return Path(value) if value and os.path.isabs(value) else home() / default


def default_config_path() -> Path:
    env = os.environ.get('BRUSKI_SKILLS_CONFIG')
    return Path(env) if env else xdg('XDG_CONFIG_HOME', '.config') / 'bruski-skills' / 'config.json'


def state_dir() -> Path:
    return xdg('XDG_STATE_HOME', '.local/state') / 'bruski-skills'


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    bs.atomic_write(path, json.dumps(data, indent=2) + '\n')


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return default
    except ValueError as exc:
        raise bs.SkillError(f'Cannot parse {path}: {exc}')


def load_config(path: Path) -> dict:
    cfg = read_json(path)
    if cfg is None:
        raise bs.SkillError(f'No configuration at {path}. Run: python3 {display(SCRIPT)} setup --agent ...')
    if not isinstance(cfg, dict) or cfg.get('format') != CONFIG_FORMAT:
        raise bs.SkillError(f'Unsupported configuration format in {path}; rerun setup')
    for key in ('checkout', 'agents', 'groups', 'openclaw_profiles'):
        if key not in cfg:
            raise bs.SkillError(f'Configuration {path} lacks "{key}"; rerun setup')
    return cfg


def load_state() -> dict:
    data = read_json(state_dir() / 'state.json', {})
    return data if isinstance(data, dict) else {}


def update_state(**changes) -> None:
    data = load_state()
    data.update(changes)
    write_json(state_dir() / 'state.json', data)


@contextlib.contextmanager
def sync_lock():
    """Serialize setup/sync runs on this device (POSIX)."""
    try:
        import fcntl
    except ImportError:
        raise bs.SkillError('skill-sync requires macOS or Linux; use install-skills.py on this platform')
    path = state_dir() / 'sync.lock'
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise bs.SkillError(f'Another skill sync is running (lock: {path}); try again shortly')
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def display(path) -> str:
    """Abbreviate the home directory for readable output."""
    text, h = str(path), str(home())
    return '~' + text[len(h):] if text == h or text.startswith(h + os.sep) else text


def age(iso: Optional[str]) -> str:
    if not iso:
        return 'never'
    try:
        then = datetime.datetime.fromisoformat(iso)
    except ValueError:
        return iso
    seconds = int((datetime.datetime.now(datetime.timezone.utc) - then).total_seconds())
    for unit, size in (('d', 86400), ('h', 3600), ('m', 60)):
        if seconds >= size:
            return f'{seconds // size}{unit} ago'
    return 'just now'


# --------------------------------------------------------------------------
# Checkout

def checkout_info(root: Path) -> dict:
    if not root.is_dir():
        raise bs.SkillError(f'Checkout not found: {root}')
    try:
        top = Path(bs.git(root, 'rev-parse', '--show-toplevel').strip()).resolve()
    except bs.SkillError:
        raise bs.SkillError(f'Not a Git checkout: {root}')
    if top != root.resolve():
        raise bs.SkillError(f'{root} is inside the checkout {top}; configure the top-level directory')
    try:
        branch = bs.git(root, 'symbolic-ref', '--quiet', '--short', 'HEAD').strip()
    except bs.SkillError:
        raise bs.SkillError(f'Checkout {root} has a detached HEAD; check out a branch first')
    head = bs.git(root, 'rev-parse', 'HEAD').strip()
    try:
        upstream = bs.git(root, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}').strip()
    except bs.SkillError:
        upstream = None
    remote = None
    if upstream:
        try:
            remote = bs.git(root, 'config', f'branch.{branch}.remote').strip()
        except bs.SkillError:
            remote = None
    dirty = [line for line in bs.git(root, 'status', '--porcelain').splitlines() if line]
    return {'path': str(root), 'branch': branch, 'head': head, 'upstream': upstream,
            'remote': remote, 'dirty': dirty}


def upstream_position(root: Path, info: dict) -> dict:
    if not info['upstream']:
        return {'ref': None, 'revision': None, 'ahead': 0, 'behind': 0}
    rev = bs.git(root, 'rev-parse', '@{u}').strip()
    ahead, behind = (int(x) for x in bs.git(root, 'rev-list', '--left-right', '--count', 'HEAD...@{u}').split())
    return {'ref': info['upstream'], 'revision': rev, 'ahead': ahead, 'behind': behind}


def fetch(root: Path, info: dict) -> None:
    remote = info['remote']
    if not remote or remote == '.':
        return
    try:
        bs.git(root, 'fetch', '--quiet', '--prune', remote, timeout=180)
    except bs.SkillError as exc:
        raise bs.SkillError(f'Could not fetch from {remote} (offline or unreachable?); installed skills '
                            f'were not changed. Retry when online, or run `sync --no-fetch` to install '
                            f'the current checkout. Details: {exc}')
    update_state(last_fetch=bs.now_iso())


def last_fetch(root: Path) -> Optional[str]:
    recorded = load_state().get('last_fetch')
    if recorded:
        return recorded
    try:
        git_dir = Path(bs.git(root, 'rev-parse', '--absolute-git-dir').strip())
        mtime = (git_dir / 'FETCH_HEAD').stat().st_mtime
    except (bs.SkillError, OSError):
        return None
    return datetime.datetime.fromtimestamp(mtime, datetime.timezone.utc).replace(microsecond=0).isoformat()


# --------------------------------------------------------------------------
# Destinations

def destinations(cfg: dict, marketplace: str, owners: Dict[str, List[str]]) -> List[bs.Destination]:
    std = bs.standard_destinations(home())
    out = []
    for agent in cfg['agents']:
        if agent == 'openclaw':
            for profile, path in sorted(cfg['openclaw_profiles'].items()):
                out.append(bs.Destination(f'openclaw:{profile}', 'openclaw', Path(path)))
        elif agent == 'claude':
            out.append(bs.Destination('claude', 'claude', std['claude'],
                                      bs.claude_exclusions(home(), marketplace, owners)))
        else:
            out.append(bs.Destination(agent, agent, std[agent]))
    return out


def selected_groups(cfg: dict) -> Optional[List[str]]:
    return None if cfg['groups'] == 'all' else list(cfg['groups'])


# --------------------------------------------------------------------------
# Commands

def cmd_setup(args) -> int:
    agents = []
    for a in args.agent or []:
        agents.extend(['codex', 'claude'] if a == 'both' else [a])
    profiles: Dict[str, str] = {}
    for spec in args.openclaw_profile or []:
        name, sep, raw = spec.partition('=')
        if not sep or not PROFILE_RE.match(name) or not raw:
            raise bs.SkillError(f'--openclaw-profile expects NAME=SKILLS_DIR, got {spec!r}')
        path = Path(os.path.expanduser(raw))
        if not path.is_absolute():
            raise bs.SkillError(f'OpenClaw skills directory must be absolute: {raw}')
        if not path.is_dir() and not path.parent.is_dir():
            raise bs.SkillError(f'Neither {path} nor its parent exists; check the OpenClaw profile location')
        if name in profiles:
            raise bs.SkillError(f'Duplicate OpenClaw profile: {name}')
        profiles[name] = str(path)
    if profiles and 'openclaw' not in agents:
        agents.append('openclaw')
    if 'openclaw' in agents and not profiles:
        raise bs.SkillError('OpenClaw needs at least one --openclaw-profile NAME=SKILLS_DIR. Skill folders '
                            'differ per profile and installation, so this tool does not guess one.')
    if not agents:
        raise bs.SkillError('Choose at least one --agent (codex, claude, openclaw, both)')
    agents = [a for a in AGENTS if a in agents]
    paths = [p for p in profiles.values()]
    if len(set(paths)) != len(paths):
        raise bs.SkillError('Two OpenClaw profiles point at the same skills directory')

    checkout = Path(os.path.expanduser(args.checkout)).resolve() if args.checkout else ROOT
    info = checkout_info(checkout)
    source = bs.GitRevisionSource(checkout, 'HEAD')
    _, groups = bs.parse_catalog(source.catalog())
    if args.group:
        unknown = [g for g in args.group if g not in groups]
        if unknown:
            raise bs.SkillError('Unknown group(s): ' + ', '.join(unknown) + '. Available: ' + ', '.join(groups))
    cfg = {'format': CONFIG_FORMAT, 'checkout': str(checkout), 'agents': agents,
           'groups': list(dict.fromkeys(args.group)) if args.group else 'all',
           'openclaw_profiles': profiles}
    path = args.config
    old = read_json(path)
    print(f'Configuration: {display(path)}' + (' (unchanged)' if old == cfg else ''))
    print(f'  checkout: {display(checkout)} ({info["branch"]}, upstream {info["upstream"] or "none"})')
    print(f'  agents:   {", ".join(agents)}')
    print(f'  groups:   ' + ('all (including groups added later)' if cfg['groups'] == 'all'
                             else ', '.join(cfg['groups'])))
    for name, p in profiles.items():
        print(f'  openclaw: {name} -> {display(p)}')
    if not info['upstream']:
        print('  warning: the branch has no upstream; sync will need --no-fetch until one is set')
    if args.dry_run:
        print('Dry run: configuration not written.')
        return run_sync(cfg, dry_run=True, no_fetch=args.no_fetch) if not args.no_sync else 0
    if args.no_sync:
        with sync_lock():
            write_json(path, cfg)
        print('Configuration saved. Run `sync` to install.')
        return 0
    with sync_lock():
        write_json(path, cfg)
        return run_sync(cfg, dry_run=False, no_fetch=args.no_fetch, locked=True)


def cmd_sync(args) -> int:
    cfg = load_config(args.config)
    if args.scheduled and not args.dry_run:
        return scheduled(lambda: run_sync(cfg, dry_run=False, no_fetch=args.no_fetch))
    return run_sync(cfg, dry_run=args.dry_run, no_fetch=args.no_fetch)


def scheduled(fn) -> int:
    """Run fn appending its output to the rotating sync log."""
    log = state_dir() / 'sync.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists() and log.stat().st_size > LOG_LIMIT:
        os.replace(log, log.with_name('sync.log.1'))
    with open(log, 'a', encoding='utf-8') as handle:
        console = sys.__stdout__   # launchd/journald also capture it; may be None

        class Tee:
            def write(self, text):
                handle.write(text)
                if console:
                    console.write(text)

            def flush(self):
                handle.flush()
                if console:
                    console.flush()
        tee = Tee()
        tee.write(f'--- {bs.now_iso()} scheduled sync\n')
        with contextlib.redirect_stdout(tee), contextlib.redirect_stderr(tee):
            code = report_errors(fn)
        tee.write(f'--- exit {code}\n')
        return code


def run_sync(cfg: dict, dry_run: bool, no_fetch: bool, locked: bool = False) -> int:
    if dry_run:
        return _sync(cfg, dry_run, no_fetch)
    with contextlib.nullcontext() if locked else sync_lock():
        try:
            return _sync(cfg, dry_run, no_fetch)
        except bs.SkillError as exc:
            update_state(last_attempt={'at': bs.now_iso(), 'ok': False, 'error': str(exc).splitlines()[0]})
            raise


def _sync(cfg: dict, dry_run: bool, no_fetch: bool) -> int:
    root = Path(cfg['checkout'])
    info = checkout_info(root)
    if info['dirty']:
        raise bs.SkillError(f'Checkout {display(root)} has uncommitted changes; commit, stash or discard '
                            'them first:\n  ' + '\n  '.join(info['dirty'][:10]))
    if not info['upstream'] and not no_fetch:
        raise bs.SkillError(f'Branch {info["branch"]} has no upstream. Set one with '
                            '`git branch --set-upstream-to origin/<branch>`, or use --no-fetch.')
    if dry_run:
        print('Dry run: no fetch, no checkout or installation changes. Using upstream as last fetched '
              f'({age(last_fetch(root))}).')
    elif not no_fetch:
        fetch(root, info)
    pos = upstream_position(root, info)
    if pos['ahead'] and pos['behind'] and not no_fetch:
        raise bs.SkillError(f'Checkout has diverged from {pos["ref"]} ({pos["ahead"]} local, '
                            f'{pos["behind"]} upstream commits). Rebase or reset it manually, then sync.')
    behind = pos['behind'] and not no_fetch
    target = pos['revision'] if behind else info['head']
    if pos['ahead'] and not no_fetch:
        print(f'Note: checkout is {pos["ahead"]} commit(s) ahead of {pos["ref"]}; installing local HEAD. '
              'Push so other devices receive it.')
    source = bs.GitRevisionSource(root, target)
    marketplace, groups, wanted, owners, files = bs.load_selected(source, selected_groups(cfg))
    dests = destinations(cfg, marketplace, owners)
    for dest in dests:
        if dest.agent == 'openclaw' and not dest.path.is_dir() and not dest.path.parent.is_dir():
            raise bs.SkillError(f'OpenClaw location for {dest.key} no longer exists: {dest.path}. '
                                'Rerun setup with the current profile location.')
    plans = bs.preflight(dests, wanted, files)

    verb = 'would fast-forward' if dry_run else 'fast-forwarding'
    if behind:
        print(f'Checkout {display(root)}: {verb} {info["head"][:12]} -> {target[:12]} ({pos["behind"]} commit(s))')
    else:
        print(f'Checkout {display(root)}: at {target[:12]}')
    for plan in plans:
        print_plan(plan, dry_run)
    if dry_run:
        return 0
    if behind:
        bs.git(root, 'merge', '--ff-only', '--quiet', target)
    meta = {'format': 2, 'revision': target, 'source': 'skill-sync.py',
            'groups': cfg['groups'], 'checkout': str(root)}
    bs.apply(plans, files, meta, log=lambda _m: None)
    update_state(last_sync={'at': bs.now_iso(), 'revision': target,
                            'destinations': [p.dest.key for p in plans]},
                 last_attempt={'at': bs.now_iso(), 'ok': True})
    changed = sum(len(p.writes) for p in plans)
    print(f'Sync complete at {target[:12]}: {changed} skill install(s). '
          'New skills are picked up on the next turn or session; restart the agent if one is missing.')
    return 0


def print_plan(plan: bs.DestinationPlan, dry_run: bool) -> None:
    head = f'{plan.dest.key} ({display(plan.dest.path)})'
    writes = plan.writes
    verb = 'would install' if dry_run else 'installing'
    print(f'  {head}: ' + (f'{verb} {", ".join(writes)}' if writes else 'up to date'))
    notes: Dict[tuple, List[str]] = {}
    for state in plan.states:
        if state.label in (bs.RETIRED, bs.MARKETPLACE, bs.DUPLICATE):
            notes.setdefault((state.label, state.detail), []).append(state.name)
    for (label, detail), names in notes.items():
        print(f'    {label}: {", ".join(names)} - {detail}')


def cmd_status(args) -> int:
    cfg = load_config(args.config)
    root = Path(cfg['checkout'])
    info = checkout_info(root)
    fetch_error = None
    if args.fetch:
        try:
            fetch(root, info)
        except bs.SkillError as exc:
            fetch_error = str(exc)
    pos = upstream_position(root, info)
    source = bs.GitRevisionSource(root, 'HEAD')
    catalog = source.catalog()
    marketplace, groups, wanted, owners, files = bs.load_selected(source, selected_groups(cfg))
    hashes = {n: {rel: bs.sha256(f.data) for rel, f in fs.items()} for n, fs in files.items()}
    upstream_new: List[str] = []
    if pos['behind']:
        try:
            up = bs.GitRevisionSource(root, pos['revision'])
            _, up_groups = bs.parse_catalog(up.catalog())
            up_wanted, _ = bs.resolve_selection(up_groups, selected_groups(cfg))
            upstream_new = [s for s in up_wanted if s not in wanted]
        except bs.SkillError:
            pass

    dest_reports = []
    worst = 0
    for dest in destinations(cfg, marketplace, owners):
        try:
            plan = bs.classify(dest, wanted, hashes)
        except bs.RefusedError as exc:
            dest_reports.append({'key': dest.key, 'agent': dest.agent, 'path': str(dest.path),
                                 'result': 'conflict', 'error': str(exc), 'skills': {}})
            worst = 2
            continue
        labels = {label: plan.by_label(label) for label in bs.LABELS}
        details = {s.name: s.detail for s in plan.states if s.detail}
        result = 'conflict' if plan.conflicts else 'updates' if plan.writes else 'ok'
        worst = max(worst, SEVERITY[result], key=SEVERITY_RANK.index)
        dest_reports.append({
            'key': dest.key, 'agent': dest.agent, 'path': str(dest.path), 'result': result,
            'recorded_revision': plan.meta.get('revision'), 'installed_at': plan.meta.get('installed_at'),
            'skills': {k: v for k, v in labels.items() if v}, 'details': details})
    if pos['behind'] or upstream_new:
        worst = max(worst, 3, key=SEVERITY_RANK.index)
    if fetch_error:
        worst = 1   # the caller asked for fresh upstream information and did not get it
    report = {
        'checkout': {'path': str(root), 'branch': info['branch'], 'head': info['head'],
                     'dirty': bool(info['dirty']),
                     'catalog_version': (catalog.get('metadata') or {}).get('version')},
        'upstream': dict(pos, last_fetch=last_fetch(root), fetched_now=args.fetch and not fetch_error,
                         fetch_error=fetch_error, new_skills=upstream_new),
        'selection': {'groups': cfg['groups'], 'available_groups': list(groups), 'skills': wanted},
        'last_sync': load_state().get('last_sync'),
        'last_attempt': load_state().get('last_attempt'),
        'destinations': dest_reports,
        'result': {0: 'ok', 1: 'error', 2: 'conflict', 3: 'updates'}[worst],
        'exit_code': worst,
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_status(report)
    return worst


def print_status(r: dict) -> None:
    c, u = r['checkout'], r['upstream']
    print(f'Checkout  {display(c["path"])} on {c["branch"]} at {c["head"][:12]}'
          f' (catalog {c["catalog_version"] or "?"})' + ('  [uncommitted changes]' if c['dirty'] else ''))
    if u['ref']:
        rel = []
        if u['behind']:
            rel.append(f'{u["behind"]} behind')
        if u['ahead']:
            rel.append(f'{u["ahead"]} ahead')
        print(f'Upstream  {u["ref"]} at {u["revision"][:12]}: {", ".join(rel) or "up to date"};'
              f' last fetched {age(u["last_fetch"])}' + ('' if u['fetched_now'] else
                                                         ' (use --fetch to refresh)'))
        if u['new_skills']:
            print(f'          upstream adds: {", ".join(u["new_skills"])}')
        if u['fetch_error']:
            print(f'          fetch failed: {u["fetch_error"].splitlines()[0]}')
    else:
        print('Upstream  none configured')
    groups = r['selection']['groups']
    print('Groups    ' + ('all: ' + ', '.join(r['selection']['available_groups']) if groups == 'all'
                          else ', '.join(groups)))
    last = r['last_attempt'] or {}
    if last and not last.get('ok'):
        print(f'Last sync FAILED {age(last.get("at"))}: {last.get("error")}')
    for d in r['destinations']:
        rec = d.get('recorded_revision')
        print(f'\n{d["key"]}  {display(d["path"])}  [{d["result"]}]')
        if d.get('error'):
            print(f'  {d["error"]}')
            continue
        print(f'  recorded install: {rec[:12] if rec else "none"}'
              + (f' ({age(d["installed_at"])})' if d.get('installed_at') else ''))
        for label in bs.LABELS:
            names = d['skills'].get(label)
            if names:
                print(f'  {label:<11} {", ".join(names)}')
        flagged = {n for label in bs.CONFLICTS + (bs.DUPLICATE,) for n in d['skills'].get(label, [])}
        for name, detail in d.get('details', {}).items():
            if name in flagged:
                print(f'    {name}: {detail}')
    advice = {'ok': 'Everything is in sync.',
              'error': 'Could not refresh upstream information; local results above may be stale.',
              'updates': f'Updates available: run python3 {display(SCRIPT)} sync',
              'conflict': 'Conflicts: preserve or move the listed copies, then sync.'}
    print('\n' + advice[r['result']])


# --------------------------------------------------------------------------
# Scheduling

def detect_platform(choice: str) -> str:
    if choice != 'auto':
        return choice
    if sys.platform == 'darwin':
        return 'macos'
    if sys.platform.startswith('linux'):
        return 'linux'
    raise bs.SkillError(f'No scheduler support for {sys.platform}; run sync manually or from cron')


def sync_command(args) -> List[str]:
    # Pass the resolved configuration explicitly: schedulers do not inherit the shell's
    # XDG_CONFIG_HOME / BRUSKI_SKILLS_CONFIG.
    return [args.python, str(SCRIPT), '--config', str(args.config), 'sync', '--scheduled']


def scheduler_env() -> Dict[str, str]:
    """Environment the scheduled job needs to find the same state directory."""
    value = os.environ.get('XDG_STATE_HOME')
    return {'XDG_STATE_HOME': value} if value and os.path.isabs(value) else {}


def launchd_files(args) -> Dict[Path, bytes]:
    logs = state_dir()
    env = {'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'}
    env.update(scheduler_env())
    plist = {
        'Label': LAUNCHD_LABEL,
        'ProgramArguments': sync_command(args),
        'RunAtLoad': True,                       # runs at login / when loaded
        'StartInterval': args.interval * 60,
        'StandardOutPath': str(logs / 'launchd.log'),
        'StandardErrorPath': str(logs / 'launchd.log'),
        'EnvironmentVariables': env,
        'ProcessType': 'Background',
        'LowPriorityIO': True,
    }
    path = home() / 'Library' / 'LaunchAgents' / f'{LAUNCHD_LABEL}.plist'
    return {path: plistlib.dumps(plist)}


def systemd_quote(arg: str, exec_line: bool = True) -> str:
    """Quote for ExecStart= (escape %, $) or Environment= (escape % only)."""
    if '\n' in arg:
        raise bs.SkillError(f'Cannot place a newline in a systemd unit: {arg!r}')
    text = arg.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%')
    return '"' + (text.replace('$', '$$') if exec_line else text) + '"'


def systemd_files(args) -> Dict[Path, bytes]:
    unit_dir = xdg('XDG_CONFIG_HOME', '.config') / 'systemd' / 'user'
    env_lines = ''.join(f'Environment={systemd_quote(f"{k}={v}", exec_line=False)}\n'
                        for k, v in scheduler_env().items())
    service = (
        '[Unit]\n'
        'Description=Sync shared agent skills (bruski-skills)\n'
        'Wants=network-online.target\n'
        'After=network-online.target\n\n'
        '[Service]\n'
        'Type=oneshot\n'
        f'{env_lines}'
        f'ExecStart={" ".join(systemd_quote(a) for a in sync_command(args))}\n'
    )
    timer = (
        '[Unit]\n'
        'Description=Periodically sync shared agent skills (bruski-skills)\n\n'
        '[Timer]\n'
        'OnStartupSec=2min\n'
        f'OnUnitActiveSec={args.interval}min\n'
        f'Unit={SYSTEMD_UNIT}.service\n\n'
        '[Install]\n'
        'WantedBy=timers.target\n'
    )
    return {unit_dir / f'{SYSTEMD_UNIT}.service': service.encode(),
            unit_dir / f'{SYSTEMD_UNIT}.timer': timer.encode()}


def scheduler_commands(platform: str, files: Dict[Path, bytes], action: str):
    """Return [(command, must_succeed)] for activating or deactivating the job."""
    if platform == 'macos':
        plist = str(next(iter(files)))
        domain = f'gui/{os.getuid()}'
        bootout = (['launchctl', 'bootout', f'{domain}/{LAUNCHD_LABEL}'], False)
        if action == 'activate':   # reload so a replaced plist takes effect
            return [bootout, (['launchctl', 'bootstrap', domain, plist], True)]
        return [bootout]
    if action == 'activate':
        return [(['systemctl', '--user', 'daemon-reload'], True),
                (['systemctl', '--user', 'enable', '--now', f'{SYSTEMD_UNIT}.timer'], True)]
    return [(['systemctl', '--user', 'disable', '--now', f'{SYSTEMD_UNIT}.timer'], False)]


def cmd_schedule(args) -> int:
    platform = detect_platform(args.platform)
    if args.interval < 5:
        raise bs.SkillError('--interval must be at least 5 minutes')
    load_config(args.config)  # scheduling an unconfigured device would only log errors
    files = launchd_files(args) if platform == 'macos' else systemd_files(args)
    log = state_dir() / 'sync.log'
    if args.action == 'show':
        for path, data in files.items():
            state = 'installed' if path.exists() else 'not installed'
            if path.exists() and path.read_bytes() != data:
                state = 'installed, differs from the generated version'
            print(f'# {display(path)} ({state})\n{data.decode()}')
        print(f'# log: {display(log)}')
        return 0
    if args.action == 'install':
        for path, data in files.items():
            if path.is_symlink():
                raise bs.RefusedError(f'Refusing to overwrite symlink {path}')
            if path.exists() and path.read_bytes() != data and not args.replace:
                raise bs.RefusedError(f'{path} exists with different content; use --replace to overwrite it')
        for path, data in files.items():
            if args.dry_run:
                print(f'Would write {display(path)}')
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            state_dir().mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            print(f'Wrote {display(path)}')
        commands = scheduler_commands(platform, files, 'activate')
        run_or_show(commands, args.activate and not args.dry_run, 'activate')
        print(f'Every {args.interval} min and at login: {" ".join(sync_command(args))}')
        print(f'Log: {display(log)}')
        return 0
    # uninstall
    commands = scheduler_commands(platform, files, 'deactivate')
    run_or_show(commands, args.deactivate and not args.dry_run, 'deactivate')
    for path in files:
        if path.exists() or path.is_symlink():
            if args.dry_run:
                print(f'Would remove {display(path)}')
            else:
                path.unlink()
                print(f'Removed {display(path)}')
    if platform == 'linux' and args.deactivate and not args.dry_run:
        run_or_show([(['systemctl', '--user', 'daemon-reload'], False)], True, 'reload')
    print(f'Logs are kept in {display(state_dir())}.')
    return 0


def run_or_show(commands, run: bool, what: str) -> None:
    if not run:
        flag = '--activate' if what == 'activate' else '--deactivate'
        print(f'Not changing the live scheduler. To {what}, rerun with {flag} or run:')
        for c, _ in commands:
            print('  ' + shlex.join(c))
        return
    for c, must_succeed in commands:
        print('Running: ' + shlex.join(c))
        proc = subprocess.run(c)
        if proc.returncode != 0 and must_succeed:
            raise bs.SkillError(f'{shlex.join(c)} exited with {proc.returncode}')


# --------------------------------------------------------------------------

def report_errors(fn) -> int:
    try:
        return fn()
    except bs.SkillError as exc:
        kind = 'Refused' if isinstance(exc, bs.RefusedError) else 'Error'
        print(f'{kind}: {exc}', file=sys.stderr)
        return exc.exit_code
    except OSError as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', type=Path, default=None,
                        help='configuration file (default: %(prog)s uses ~/.config/bruski-skills/config.json)')
    sub = parser.add_subparsers(dest='command', required=True)

    p = sub.add_parser('setup', help='record this device and run a first sync')
    p.add_argument('--agent', nargs='+', choices=['codex', 'claude', 'openclaw', 'both'],
                   help='agents on this device (openclaw is implied by --openclaw-profile)')
    p.add_argument('--openclaw-profile', action='append', metavar='NAME=SKILLS_DIR',
                   help="an OpenClaw profile's skills directory; repeat for several profiles")
    p.add_argument('--group', nargs='+', help='install only these groups (default: all, including future groups)')
    p.add_argument('--checkout', help='repository checkout (default: the one containing this script)')
    p.add_argument('--dry-run', action='store_true', help='show the configuration and plan; write nothing')
    p.add_argument('--no-sync', action='store_true', help='save configuration without installing')
    p.add_argument('--no-fetch', action='store_true', help='install the current checkout without fetching')
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser('sync', help='fast-forward the checkout and install updates')
    p.add_argument('--dry-run', action='store_true', help='preview against the last fetch; write nothing')
    p.add_argument('--no-fetch', action='store_true', help='install the current checkout without fetching')
    p.add_argument('--scheduled', action='store_true', help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_sync)

    p = sub.add_parser('status', help='report versions and drift for every destination')
    p.add_argument('--fetch', action='store_true', help='fetch the upstream first (otherwise offline)')
    p.add_argument('--json', action='store_true', help='machine-readable output')
    p.set_defaults(func=cmd_status)

    p = sub.add_parser('schedule', help='periodic sync via launchd (macOS) or a systemd user timer (Linux)')
    p.add_argument('action', choices=['install', 'uninstall', 'show'])
    p.add_argument('--interval', type=int, default=60, help='minutes between syncs (default 60)')
    p.add_argument('--platform', choices=['auto', 'macos', 'linux'], default='auto')
    p.add_argument('--python', default=sys.executable, help='interpreter for scheduled runs')
    p.add_argument('--activate', action='store_true', help='also load the job into launchd/systemd now')
    p.add_argument('--deactivate', action='store_true', help='also unload the job before removing it')
    p.add_argument('--replace', action='store_true', help='overwrite a differing scheduler file')
    p.add_argument('--dry-run', action='store_true')
    p.set_defaults(func=cmd_schedule)

    args = parser.parse_args(argv)
    args.config = (Path(os.path.expanduser(str(args.config))).resolve() if args.config
                   else default_config_path())
    return report_errors(lambda: args.func(args))


if __name__ == '__main__':
    sys.exit(main())
