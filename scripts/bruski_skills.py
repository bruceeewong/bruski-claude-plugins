"""Shared engine for copying this repository's skills into agent skill folders.

Used by ``install-skills.py`` (one-shot copy from the working tree) and
``skill-sync.py`` (per-device setup, sync, status, and scheduling). Standard
library only; Python 3.9+.

Each destination folder (for example ``~/.agents/skills``) holds a manifest,
``.bruski-skills.json``, that maps every managed skill name to the SHA-256 of
each file this tool last wrote. A reserved ``_bruski`` key stores metadata
such as the installed Git revision. The legacy layout (skill name -> hashes)
is preserved, so older copies of the installer can still read the manifest.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

MARKER = '.bruski-skills.json'
META_KEY = '_bruski'
CATALOG = '.claude-plugin/marketplace.json'
NAME_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
JUNK_PARTS = {'.DS_Store', '__pycache__'}
STAGING_PREFIX = '.bruski-staging-'

# Status labels. CONFLICTS block installation; PENDING are applied by sync.
CURRENT, NEW, MISSING, OUTDATED = 'current', 'new', 'missing', 'outdated'
MODIFIED, UNMANAGED, INVALID = 'modified', 'unmanaged', 'invalid'
RETIRED, MARKETPLACE, DUPLICATE = 'retired', 'marketplace', 'duplicate'
CONFLICTS = (MODIFIED, UNMANAGED, INVALID)
PENDING = (NEW, MISSING, OUTDATED)
LABELS = (CURRENT, NEW, MISSING, OUTDATED, MODIFIED, UNMANAGED, INVALID,
          RETIRED, MARKETPLACE, DUPLICATE)


class SkillError(Exception):
    """Operational failure (Git, configuration, I/O). Exit code 1."""
    exit_code = 1


class RefusedError(SkillError):
    """Refusal that protects content: conflicts, symlinks, unsafe catalog. Exit code 2."""
    exit_code = 2


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def is_junk(rel: str) -> bool:
    """OS/interpreter litter that must not count as a local edit."""
    parts = rel.split('/')
    return any(p in JUNK_PARTS for p in parts) or rel.endswith('.pyc')


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_hashes(hashes: Dict[str, str]) -> Dict[str, str]:
    return {k: v for k, v in hashes.items() if isinstance(v, str) and not is_junk(k)}


@dataclass
class SkillFile:
    data: bytes
    executable: bool = False


# --------------------------------------------------------------------------
# Catalog

def skill_name_from_path(path: str) -> str:
    """Map a catalog entry such as ``./skills/foo`` to ``foo``; reject anything else."""
    if not isinstance(path, str):
        raise RefusedError(f'Invalid catalog skill path: {path!r}')
    p = PurePosixPath(path)
    parts = [x for x in p.parts if x != '.']
    if p.is_absolute() or len(parts) != 2 or parts[0] != 'skills' or not NAME_RE.match(parts[1]):
        raise RefusedError(f'Invalid catalog skill path {path!r}; expected ./skills/<skill-name>')
    return parts[1]


def parse_catalog(catalog) -> Tuple[str, Dict[str, List[str]]]:
    """Return (marketplace name, ordered {group: [skill names]})."""
    if not isinstance(catalog, dict) or not isinstance(catalog.get('plugins'), list):
        raise RefusedError(f'{CATALOG} must contain a "plugins" list')
    groups: Dict[str, List[str]] = {}
    for plugin in catalog['plugins']:
        name = plugin.get('name') if isinstance(plugin, dict) else None
        skills = plugin.get('skills') if isinstance(plugin, dict) else None
        if not isinstance(name, str) or not NAME_RE.match(name) or not isinstance(skills, list):
            raise RefusedError(f'Invalid plugin entry in {CATALOG}: {plugin!r}')
        if name in groups:
            raise RefusedError(f'Duplicate group in {CATALOG}: {name}')
        groups[name] = [skill_name_from_path(s) for s in skills]
    return str(catalog.get('name') or ''), groups


def resolve_selection(groups: Dict[str, List[str]], selected: Optional[List[str]]):
    """Return (ordered skill names, {skill: [groups]}). ``None`` selects all groups."""
    chosen = list(groups) if selected is None else list(selected)
    unknown = [g for g in chosen if g not in groups]
    if unknown:
        raise SkillError('Unknown group(s): ' + ', '.join(unknown)
                         + '. Available: ' + ', '.join(groups))
    owners: Dict[str, List[str]] = {}
    for g in chosen:
        for s in groups[g]:
            owners.setdefault(s, []).append(g)
    return list(owners), owners


# --------------------------------------------------------------------------
# Sources

class WorkingTreeSource:
    """Skills as they exist on disk in a checkout (legacy installer behaviour)."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.revision, self.dirty = git_head(self.root)
        self.label = 'working tree'

    def catalog(self):
        path = self.root / CATALOG
        if path.is_symlink():
            raise RefusedError(f'Catalog is a symlink: {path}')
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except ValueError as exc:
            raise RefusedError(f'Cannot parse {path}: {exc}')

    def skill_files(self, name: str) -> Dict[str, SkillFile]:
        skills_root = self.root / 'skills'
        folder = skills_root / name
        if skills_root.is_symlink() or folder.is_symlink():
            raise RefusedError(f'Skill source is a symlink: {folder}')
        if not (folder / 'SKILL.md').is_file():
            raise RefusedError(f'Invalid skill source (missing SKILL.md): {folder}')
        files, links = walk_files(folder)
        if links:
            raise RefusedError(f'Skill contains symlinks: {folder} ({", ".join(links)})')
        out = {}
        for rel in files:
            p = folder / rel
            out[rel] = SkillFile(p.read_bytes(), bool(p.stat().st_mode & 0o111))
        return out


class GitRevisionSource:
    """Skills as committed at a specific revision; ignores untracked and ignored files."""

    def __init__(self, root: Path, rev: str):
        self.root = Path(root)
        self.revision = git(self.root, 'rev-parse', '--verify', rev + '^{commit}').strip()
        self.dirty = False
        self.label = self.revision[:12]

    def catalog(self):
        try:
            text = git(self.root, 'show', f'{self.revision}:{CATALOG}')
        except SkillError as exc:
            raise RefusedError(f'Cannot read {CATALOG} at {self.label}: {exc}')
        try:
            return json.loads(text)
        except ValueError as exc:
            raise RefusedError(f'Cannot parse {CATALOG} at {self.label}: {exc}')

    def skill_files(self, name: str) -> Dict[str, SkillFile]:
        prefix = f'skills/{name}'
        top = git(self.root, 'ls-tree', '-z', self.revision, '--', prefix).split('\0')
        top = [t for t in top if t]
        if not top or not top[0].split(None, 2)[1] == 'tree':
            kind = 'a symlink or file' if top else 'missing'
            raise RefusedError(f'Invalid skill source at {self.label}: {prefix} is {kind}')
        out = {}
        links = []
        for entry in git(self.root, 'ls-tree', '-r', '-z', self.revision, '--', prefix + '/').split('\0'):
            if not entry:
                continue
            meta, path = entry.split('\t', 1)
            mode, kind, obj = meta.split()
            rel = path[len(prefix) + 1:]
            if mode == '120000':
                links.append(rel)
                continue
            if kind != 'blob':
                raise RefusedError(f'Unsupported entry in {prefix} at {self.label}: {rel} ({kind})')
            if is_junk(rel):
                continue
            data = git_bytes(self.root, 'cat-file', 'blob', obj)
            out[rel] = SkillFile(data, mode == '100755')
        if links:
            raise RefusedError(f'Skill contains symlinks at {self.label}: {prefix} ({", ".join(links)})')
        if 'SKILL.md' not in out:
            raise RefusedError(f'Invalid skill source (missing SKILL.md) at {self.label}: {prefix}')
        return out


# --------------------------------------------------------------------------
# Git helpers

def git_env():
    env = dict(os.environ)
    env['GIT_TERMINAL_PROMPT'] = '0'
    env['GIT_OPTIONAL_LOCKS'] = '0'   # `git status` must not rewrite the index (dry runs write nothing)
    env.setdefault('GIT_SSH_COMMAND', 'ssh -o BatchMode=yes')
    return env


def git_bytes(root: Path, *args: str, timeout: Optional[float] = 60) -> bytes:
    try:
        proc = subprocess.run(['git', '-C', str(root), *args], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=git_env(), timeout=timeout)
    except FileNotFoundError:
        raise SkillError('git is not installed or not on PATH')
    except subprocess.TimeoutExpired:
        raise SkillError(f'git {args[0]} timed out after {timeout}s')
    if proc.returncode != 0:
        msg = proc.stderr.decode('utf-8', 'replace').strip() or f'exit {proc.returncode}'
        raise SkillError(f'git {" ".join(args[:2])} failed: {msg}')
    return proc.stdout


def git(root: Path, *args: str, timeout: Optional[float] = 60) -> str:
    return git_bytes(root, *args, timeout=timeout).decode('utf-8', 'replace')


def git_head(root: Path) -> Tuple[Optional[str], bool]:
    """Best-effort (HEAD revision, dirty) for metadata; (None, False) outside Git."""
    try:
        head = git(root, 'rev-parse', '--verify', 'HEAD').strip()
        dirty = bool(git(root, 'status', '--porcelain').strip())
        return head, dirty
    except SkillError:
        return None, False


# --------------------------------------------------------------------------
# Destinations and manifests

def walk_files(folder: Path) -> Tuple[List[str], List[str]]:
    """Return (sorted regular file paths, symlink paths) relative to folder, skipping junk."""
    files, links = [], []
    for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
        base = Path(dirpath)
        for name in list(dirnames):
            p = base / name
            rel = p.relative_to(folder).as_posix()
            if p.is_symlink():
                dirnames.remove(name)
                if not is_junk(rel):
                    links.append(rel)
            elif is_junk(rel):
                dirnames.remove(name)
        for name in filenames:
            p = base / name
            rel = p.relative_to(folder).as_posix()
            if is_junk(rel):
                continue
            if p.is_symlink():
                links.append(rel)
            elif p.is_file():
                files.append(rel)
    return sorted(files), sorted(links)


def dir_hashes(folder: Path) -> Dict[str, str]:
    files, _ = walk_files(folder)
    return {rel: sha256((folder / rel).read_bytes()) for rel in files}


@dataclass
class Destination:
    key: str            # codex | claude | openclaw:<profile>
    agent: str
    path: Path
    # Skills that must not be installed here, with an explanation (Claude marketplace).
    excluded: Dict[str, str] = field(default_factory=dict)


def read_manifest(target: Path) -> Tuple[Dict[str, Dict[str, str]], dict]:
    marker = target / MARKER
    if marker.is_symlink():
        raise RefusedError(f'Refusing symlink manifest: {marker}')
    if not marker.exists():
        return {}, {}
    try:
        data = json.loads(marker.read_text(encoding='utf-8'))
    except ValueError as exc:
        raise RefusedError(f'Corrupt manifest {marker}: {exc}; move it aside and resolve manually')
    if not isinstance(data, dict):
        raise RefusedError(f'Corrupt manifest {marker}: expected an object')
    meta = data.get(META_KEY) if isinstance(data.get(META_KEY), dict) else {}
    skills = {k: clean_hashes(v) for k, v in data.items()
              if k != META_KEY and isinstance(v, dict)}
    return skills, meta


def atomic_write(path: Path, text: str) -> None:
    """Write via a unique temporary file (never follows a pre-existing symlink) and rename."""
    fd, tmp = tempfile.mkstemp(prefix='.' + path.name + '.', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def write_manifest(target: Path, skills: Dict[str, Dict[str, str]], meta: dict) -> None:
    data = {k: skills[k] for k in sorted(skills)}
    data[META_KEY] = meta
    marker = target / MARKER
    if marker.is_symlink():
        raise RefusedError(f'Refusing symlink manifest: {marker}')
    atomic_write(marker, json.dumps(data, indent=2) + '\n')


@dataclass
class SkillState:
    name: str
    label: str
    detail: str = ''


@dataclass
class DestinationPlan:
    dest: Destination
    manifest: Dict[str, Dict[str, str]]
    meta: dict
    states: List[SkillState]
    target_exists: bool

    def by_label(self, label: str) -> List[str]:
        return [s.name for s in self.states if s.label == label]

    @property
    def writes(self) -> List[str]:
        return [s.name for s in self.states if s.label in PENDING]

    @property
    def conflicts(self) -> List[SkillState]:
        return [s for s in self.states if s.label in CONFLICTS]


def classify(dest: Destination, wanted: List[str], hashes: Dict[str, Dict[str, str]]) -> DestinationPlan:
    """Compare a destination with the wanted skills' source hashes. Never writes."""
    target = dest.path
    if target.exists() and not target.is_dir():
        raise RefusedError(f'Destination is not a directory: {target}')
    manifest, meta = read_manifest(target) if target.is_dir() else ({}, {})
    states: List[SkillState] = []
    for name in wanted:
        folder = target / name
        if name in dest.excluded:
            if folder.is_dir() or folder.is_symlink():
                states.append(SkillState(name, DUPLICATE, dest.excluded[name]
                                         + '; a standalone copy also exists here, remove one manually'))
            else:
                states.append(SkillState(name, MARKETPLACE, dest.excluded[name]))
            continue
        source = hashes[name]
        recorded = manifest.get(name)
        if folder.is_symlink():
            states.append(SkillState(name, INVALID, f'existing symlink; resolve it manually: {folder}'))
            continue
        if not folder.exists():
            states.append(SkillState(name, MISSING if recorded is not None else NEW))
            continue
        if not folder.is_dir():
            states.append(SkillState(name, INVALID, f'not a directory: {folder}'))
            continue
        _, links = walk_files(folder)
        if links:
            states.append(SkillState(name, INVALID, f'contains symlinks ({", ".join(links)}): {folder}'))
            continue
        installed = dir_hashes(folder)
        if installed == source:
            states.append(SkillState(name, CURRENT))
        elif recorded is not None and installed == recorded:
            states.append(SkillState(name, OUTDATED))
        elif recorded is not None:
            states.append(SkillState(name, MODIFIED, f'local edits since last install: {folder}'))
        else:
            states.append(SkillState(name, UNMANAGED, f'unmanaged copy with different content: {folder}'))
    for name in sorted(set(manifest) - set(wanted)):
        if (target / name).exists() or (target / name).is_symlink():
            states.append(SkillState(name, RETIRED, 'no longer selected or in the catalog; kept for manual review'))
    return DestinationPlan(dest, manifest, meta, states, target.is_dir())


def load_selected(source, selected: Optional[List[str]]):
    """Return (marketplace name, groups, wanted skill names, owners, {skill: files})."""
    marketplace, groups = parse_catalog(source.catalog())
    wanted, owners = resolve_selection(groups, selected)
    files = {name: source.skill_files(name) for name in wanted}
    return marketplace, groups, wanted, owners, files


def preflight(dests: Iterable[Destination], wanted: List[str],
              files: Dict[str, Dict[str, SkillFile]]) -> List[DestinationPlan]:
    """Classify every destination; raise RefusedError listing all conflicts before any write."""
    hashes = {n: {rel: sha256(f.data) for rel, f in fs.items()} for n, fs in files.items()}
    plans = [classify(d, wanted, hashes) for d in dests]
    problems = [f'{p.dest.key}: {s.name} is {s.label} ({s.detail})' for p in plans for s in p.conflicts]
    if problems:
        raise RefusedError('Nothing was changed. Preserve or move these copies, then retry:\n  '
                           + '\n  '.join(problems))
    return plans


def _write_skill(target: Path, name: str, files: Dict[str, SkillFile]) -> None:
    staging = Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=str(target)))
    cleanup = True
    try:
        built = staging / name
        built.mkdir()
        for rel, f in sorted(files.items()):
            out = built / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(f.data)
            os.chmod(out, 0o755 if f.executable else 0o644)
        dest = target / name
        old = staging / (name + '.old')
        had_old = dest.exists()
        if had_old:
            os.rename(dest, old)
        try:
            os.rename(built, dest)
        except BaseException:
            if had_old:
                try:
                    os.rename(old, dest)
                except BaseException as exc:
                    cleanup = False
                    raise SkillError(f'Replacement and restore failed; the original skill is kept at '
                                     f'{old}. Restore it manually before retrying.') from exc
            raise
    finally:
        if cleanup:
            shutil.rmtree(staging, ignore_errors=True)


def apply(plans: List[DestinationPlan], files: Dict[str, Dict[str, SkillFile]],
          meta: dict, log=print) -> None:
    """Write pending skills and update each destination manifest after it succeeds."""
    for plan in plans:
        target = plan.dest.path
        target.mkdir(parents=True, exist_ok=True)
        for name in plan.writes:
            _write_skill(target, name, files[name])
            log(f'  {plan.dest.key}: installed {name}')
        manifest = {k: v for k, v in plan.manifest.items()
                    if (target / k).is_dir() and not (target / k).is_symlink()}
        for state in plan.states:
            if state.label in (CURRENT,) + PENDING:
                manifest[state.name] = {rel: sha256(f.data) for rel, f in files[state.name].items()}
        installed = sorted(s.name for s in plan.states if s.label in (CURRENT,) + PENDING)
        write_manifest(target, manifest, dict(meta, skills=installed, installed_at=now_iso()))


# --------------------------------------------------------------------------
# Agents

def standard_destinations(home: Path) -> Dict[str, Path]:
    return {'codex': home / '.agents' / 'skills', 'claude': home / '.claude' / 'skills'}


def claude_marketplace_groups(claude_dir: Path, marketplace: str) -> Dict[str, str]:
    """Groups of this marketplace enabled as Claude Code plugins at user scope.

    A plugin counts when user settings enable it, or when it is installed with
    user scope and not disabled. Project- or local-scope installs only apply in
    their project, so they do not replace a user-level standalone copy. Reads
    Claude's own files without modifying them; unknown formats are ignored.
    """
    if not marketplace:
        return {}
    suffix = '@' + marketplace
    enabled: Dict[str, object] = {}
    user_installed = set()
    try:
        data = json.loads((claude_dir / 'settings.json').read_text(encoding='utf-8'))
        if isinstance(data.get('enabledPlugins'), dict):
            enabled = data['enabledPlugins']
    except (OSError, ValueError, AttributeError):
        pass
    try:
        data = json.loads((claude_dir / 'plugins' / 'installed_plugins.json').read_text(encoding='utf-8'))
        for key, entries in (data.get('plugins') or {}).items():
            entries = entries if isinstance(entries, list) else [entries]
            if any(isinstance(e, dict) and e.get('scope', 'user') == 'user' for e in entries):
                user_installed.add(key)
    except (OSError, ValueError, AttributeError):
        pass
    out = {}
    for key in set(enabled) | user_installed:
        on = enabled.get(key) is True or (key in user_installed and enabled.get(key) is not False)
        if key.endswith(suffix) and on:
            out[key[:-len(suffix)]] = (f'provided by Claude plugin {key}; update it with '
                                      f'claude plugin update {key}')
    return out


def claude_exclusions(home: Path, marketplace: str, owners: Dict[str, List[str]]) -> Dict[str, str]:
    managed = claude_marketplace_groups(home / '.claude', marketplace)
    return {skill: managed[g] for skill, gs in owners.items() for g in gs if g in managed}
