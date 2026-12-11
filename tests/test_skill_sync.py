"""Integration tests for install-skills.py and skill-sync.py.

Every test runs the real CLIs as subprocesses against a temporary HOME, a
local bare Git remote and a device clone. Nothing touches the real home,
agent configuration, network, or scheduler. Run with:

    python3 -m unittest discover -s tests -v
"""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
TASK_SKILLS = ['task-create', 'task-read', 'task-update', 'task-list', 'task-complete', 'task-discard']


def tree_snapshot(root: Path):
    snap = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            rel = str(p.relative_to(root))
            if p.is_symlink():
                snap[rel] = 'link:' + os.readlink(p)
            elif p.is_file():
                snap[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
            else:
                snap[rel] = 'dir'
    return snap


class Sandbox:
    """Temporary home + bare remote + author clone + device clone."""

    def __init__(self, tmp: Path, name='device'):
        self.tmp = tmp
        self.home = tmp / f'home-{name}'
        self.home.mkdir()
        self.remote = tmp / 'remote.git'
        self.author = tmp / 'author'
        self.checkout = tmp / name
        gitconfig = tmp / 'gitconfig'
        if not gitconfig.exists():
            gitconfig.write_text('[user]\n\tname = Test\n\temail = test@example.invalid\n'
                                 '[init]\n\tdefaultBranch = main\n[commit]\n\tgpgsign = false\n')
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(('XDG_', 'BRUSKI_', 'GIT_', 'CLAUDE_', 'OPENCLAW_'))}
        env.update(HOME=str(self.home), GIT_CONFIG_GLOBAL=str(gitconfig), GIT_CONFIG_NOSYSTEM='1',
                   PYTHONDONTWRITEBYTECODE='1')
        self.env = env
        if not self.remote.exists():
            self._create_remote()
        self.git(tmp, 'clone', '--quiet', str(self.remote), str(self.checkout))

    def _create_remote(self):
        self.author.mkdir()
        listed = subprocess.run(['git', '-C', str(REPO), 'ls-files', '-z', '--cached', '--others',
                                 '--exclude-standard'], stdout=subprocess.PIPE, check=True).stdout
        for rel in filter(None, listed.decode().split('\0')):
            src = REPO / rel
            if not src.exists() or rel.startswith('tasks/'):
                continue
            dst = self.author / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        self.git(self.author, 'init', '--quiet', '-b', 'main')
        self.git(self.author, 'add', '-A')
        self.git(self.author, 'commit', '--quiet', '-m', 'initial')
        self.git(self.tmp, 'init', '--quiet', '--bare', str(self.remote))
        self.git(self.author, 'remote', 'add', 'origin', str(self.remote))
        self.git(self.author, 'push', '--quiet', '-u', 'origin', 'main')

    def git(self, cwd, *args):
        return subprocess.run(['git', *args], cwd=str(cwd), env=self.env, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stdout

    def run(self, *args, script='skill-sync.py', env=None):
        return subprocess.run([sys.executable, str(self.checkout / 'scripts' / script), *args],
                              env=dict(self.env, **(env or {})), cwd=str(self.tmp),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def publish(self, message, change):
        """Apply change(author_root) in the author clone, commit and push."""
        self.git(self.author, 'pull', '--quiet', '--ff-only')
        change(self.author)
        self.git(self.author, 'add', '-A')
        self.git(self.author, 'commit', '--quiet', '-m', message)
        self.git(self.author, 'push', '--quiet')

    def catalog_edit(self, root, fn):
        path = root / '.claude-plugin' / 'marketplace.json'
        data = json.loads(path.read_text())
        fn(data)
        path.write_text(json.dumps(data, indent=2) + '\n')

    @property
    def codex(self):
        return self.home / '.agents' / 'skills'

    @property
    def claude(self):
        return self.home / '.claude' / 'skills'

    def head(self):
        return self.git(self.checkout, 'rev-parse', 'HEAD').strip()

    def status(self, *extra):
        proc = self.run('status', '--json', *extra)
        return proc.returncode, json.loads(proc.stdout) if proc.stdout.strip() else None, proc


def add_skill(root: Path, name: str, group: str, body='Test skill.\n'):
    folder = root / 'skills' / name
    folder.mkdir(parents=True)
    (folder / 'SKILL.md').write_text(f'---\nname: {name}\ndescription: {body.strip()}\n---\n\n{body}')
    path = root / '.claude-plugin' / 'marketplace.json'
    data = json.loads(path.read_text())
    for plugin in data['plugins']:
        if plugin['name'] == group:
            plugin['skills'].append(f'./skills/{name}')
            break
    else:
        data['plugins'].append({'name': group, 'description': group, 'source': './', 'strict': False,
                                'skills': [f'./skills/{name}']})
    path.write_text(json.dumps(data, indent=2) + '\n')


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='skill-sync-test-')
        self.tmp = Path(self._tmp.name).resolve()
        self.sb = Sandbox(self.tmp)

    def tearDown(self):
        self._tmp.cleanup()

    def ok(self, proc, code=0):
        self.assertEqual(proc.returncode, code, f'stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}')
        return proc


class LegacyInstallerTests(Base):
    def test_dry_run_writes_nothing(self):
        before = tree_snapshot(self.sb.home)
        out = self.ok(self.sb.run('--agent', 'both', '--dry-run', script='install-skills.py')).stdout
        self.assertIn('Would copy: collaborative-writing', out)
        self.assertEqual(tree_snapshot(self.sb.home), before)

    def test_default_all_selective_and_idempotent(self):
        self.ok(self.sb.run('--agent', 'codex', '--group', 'tasks', script='install-skills.py'))
        self.assertEqual(sorted(p.name for p in self.sb.codex.iterdir() if not p.name.startswith('.')),
                         sorted(TASK_SKILLS))
        self.ok(self.sb.run('--agent', 'both', script='install-skills.py'))
        for target in (self.sb.codex, self.sb.claude):
            for name in ('collaborative-writing', 'md-to-pdf', 'todoist-cli', 'manage-inbox-notes'):
                self.assertTrue((target / name / 'SKILL.md').is_file(), target / name)
        script = self.sb.codex / 'md-to-pdf' / 'scripts' / 'md_to_pdf.py'
        self.assertTrue(os.access(script, os.X_OK), 'executable bit preserved')
        before = tree_snapshot(self.sb.home)
        out = self.ok(self.sb.run('--agent', 'both', script='install-skills.py')).stdout
        self.assertNotIn('Copy:', out)
        manifest = json.loads((self.sb.codex / '.bruski-skills.json').read_text())
        self.assertIn('task-create', manifest)
        self.assertEqual(manifest['_bruski']['source'], 'install-skills.py')
        after = tree_snapshot(self.sb.home)
        self.assertEqual({k for k in before if 'bruski-skills.json' not in k},
                         {k for k in after if 'bruski-skills.json' not in k})

    def test_conflict_in_one_destination_blocks_all(self):
        self.ok(self.sb.run('--agent', 'both', script='install-skills.py'))
        (self.sb.claude / 'task-create' / 'SKILL.md').write_text('my local edit\n')
        (self.sb.checkout / 'skills' / 'task-read' / 'SKILL.md').write_text('---\nname: task-read\n'
                                                                         'description: changed\n---\n')
        before = tree_snapshot(self.sb.home)
        proc = self.ok(self.sb.run('--agent', 'both', script='install-skills.py'), 2)
        self.assertIn('claude: task-create is modified', proc.stderr)
        self.assertEqual(tree_snapshot(self.sb.home), before)

    def test_accepts_manifest_written_by_previous_installer(self):
        # The pre-refactor installer wrote {skill: {relpath: sha}} and hashed every file.
        self.sb.codex.mkdir(parents=True)
        shutil.copytree(self.sb.checkout / 'skills' / 'task-read', self.sb.codex / 'task-read')
        (self.sb.codex / 'task-read' / '.DS_Store').write_bytes(b'finder')
        legacy = {'task-read': {str(p.relative_to(self.sb.codex / 'task-read')):
                                hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in (self.sb.codex / 'task-read').rglob('*') if p.is_file()}}
        (self.sb.codex / '.bruski-skills.json').write_text(json.dumps(legacy))
        (self.sb.checkout / 'skills' / 'task-read' / 'SKILL.md').write_text('---\nname: task-read\n'
                                                                         'description: v2\n---\n')
        self.ok(self.sb.run('--agent', 'codex', '--group', 'tasks', script='install-skills.py'))
        self.assertIn('v2', (self.sb.codex / 'task-read' / 'SKILL.md').read_text())

    def test_symlinked_destination_refused(self):
        self.sb.codex.mkdir(parents=True)
        (self.sb.codex / 'task-read').symlink_to(self.sb.checkout / 'skills' / 'task-read')
        proc = self.ok(self.sb.run('--agent', 'codex', script='install-skills.py'), 2)
        self.assertIn('symlink', proc.stderr)
        self.assertFalse((self.sb.codex / 'task-create').exists())

    def test_unknown_group_is_usage_error(self):
        proc = self.ok(self.sb.run('--agent', 'codex', '--group', 'nope', script='install-skills.py'), 2)
        self.assertIn('Unknown groups: nope', proc.stderr)


class SyncTests(Base):
    def setup_device(self, *args):
        return self.ok(self.sb.run('setup', *args))

    def test_default_all_includes_future_groups_and_explicit_stays_selective(self):
        self.setup_device('--agent', 'codex', 'claude')
        self.assertTrue((self.sb.codex / 'collaborative-writing' / 'SKILL.md').is_file())
        selective = Sandbox(self.tmp, 'selective')
        self.ok(selective.run('setup', '--agent', 'codex', '--group', 'writing'))
        self.sb.publish('add group', lambda r: add_skill(r, 'brand-new', 'extras'))
        self.ok(self.sb.run('sync'))
        self.assertTrue((self.sb.codex / 'brand-new' / 'SKILL.md').is_file())
        self.assertTrue((self.sb.claude / 'brand-new' / 'SKILL.md').is_file())
        self.ok(selective.run('sync'))
        self.assertFalse((selective.codex / 'brand-new').exists())
        self.assertEqual([p.name for p in selective.codex.iterdir() if not p.name.startswith('.')],
                         ['collaborative-writing'])
        self.assertEqual(selective.head(), self.sb.git(self.sb.author, 'rev-parse', 'HEAD').strip())

    def test_two_openclaw_profiles_and_conflict_preserves_all(self):
        work = self.tmp / 'oc-work' / 'skills'
        personal = self.tmp / 'oc-personal'
        personal.mkdir()
        work.parent.mkdir()
        self.setup_device('--agent', 'codex', '--openclaw-profile', f'work={work}',
                          '--openclaw-profile', f'personal={personal / "skills"}')
        for root in (work, personal / 'skills'):
            self.assertTrue((root / 'collaborative-writing' / 'SKILL.md').is_file())
        code, report, _ = self.sb.status()
        self.assertEqual(code, 0)
        self.assertEqual([d['key'] for d in report['destinations']],
                         ['codex', 'openclaw:personal', 'openclaw:work'])
        (work / 'task-list' / 'SKILL.md').write_text('profile-specific tweak\n')
        self.sb.publish('update', lambda r: (r / 'skills' / 'task-read' / 'SKILL.md').write_text(
            '---\nname: task-read\ndescription: v2\n---\n'))
        before, head = tree_snapshot(self.sb.codex), self.sb.head()
        before_personal = tree_snapshot(personal)
        proc = self.ok(self.sb.run('sync'), 2)
        self.assertIn('openclaw:work: task-list is modified', proc.stderr)
        self.assertEqual(tree_snapshot(self.sb.codex), before)
        self.assertEqual(tree_snapshot(personal), before_personal)
        self.assertEqual(self.sb.head(), head, 'checkout is not fast-forwarded when preflight fails')
        code, report, _ = self.sb.status('--fetch')
        self.assertEqual(code, 2)
        work_report = [d for d in report['destinations'] if d['key'] == 'openclaw:work'][0]
        self.assertEqual(work_report['skills']['modified'], ['task-list'])
        self.assertEqual(report['upstream']['behind'], 1)

    def test_openclaw_location_is_never_guessed(self):
        proc = self.ok(self.sb.run('setup', '--agent', 'openclaw'), 1)
        self.assertIn('--openclaw-profile', proc.stderr)
        proc = self.ok(self.sb.run('setup', '--openclaw-profile', 'x=/nonexistent/a/skills'), 1)
        self.assertFalse((self.sb.home / '.openclaw').exists())
        self.assertFalse((self.sb.home / '.config').exists())

    def test_repeated_setup_and_sync_are_idempotent(self):
        self.setup_device('--agent', 'both')
        before = tree_snapshot(self.sb.codex)
        out = self.setup_device('--agent', 'both').stdout
        self.assertIn('(unchanged)', out)
        out = self.ok(self.sb.run('sync')).stdout
        self.assertIn('codex (~/.agents/skills): up to date', out)
        self.assertIn('0 skill install(s)', out)
        after = tree_snapshot(self.sb.codex)
        self.assertEqual({k: v for k, v in before.items() if 'bruski-skills' not in k},
                         {k: v for k, v in after.items() if 'bruski-skills' not in k})

    def test_dirty_checkout_refused(self):
        self.setup_device('--agent', 'codex')
        self.sb.publish('update', lambda r: add_skill(r, 'later', 'tasks'))
        (self.sb.checkout / 'notes.txt').write_text('scratch')
        before, head = tree_snapshot(self.sb.codex), self.sb.head()
        proc = self.ok(self.sb.run('sync'), 1)
        self.assertIn('uncommitted changes', proc.stderr)
        self.assertIn('notes.txt', proc.stderr)
        self.assertEqual(tree_snapshot(self.sb.codex), before)
        self.assertEqual(self.sb.head(), head)

    def test_diverged_checkout_refused(self):
        self.setup_device('--agent', 'codex')
        self.sb.publish('upstream', lambda r: add_skill(r, 'upstream-only', 'tasks'))
        (self.sb.checkout / 'local.txt').write_text('local')
        self.sb.git(self.sb.checkout, 'add', '-A')
        self.sb.git(self.sb.checkout, 'commit', '--quiet', '-m', 'local')
        proc = self.ok(self.sb.run('sync'), 1)
        self.assertIn('diverged', proc.stderr)
        self.assertFalse((self.sb.codex / 'upstream-only').exists())

    def test_offline_fetch_failure_changes_nothing(self):
        self.setup_device('--agent', 'codex')
        self.sb.publish('update', lambda r: add_skill(r, 'later', 'tasks'))
        self.sb.remote.rename(self.tmp / 'remote-offline.git')
        head = self.sb.head()
        before = tree_snapshot(self.sb.codex)
        proc = self.ok(self.sb.run('sync'), 1)
        self.assertIn('Could not fetch', proc.stderr)
        self.assertEqual(tree_snapshot(self.sb.codex), before)
        self.assertEqual(self.sb.head(), head)
        code, report, _ = self.sb.status('--fetch')
        self.assertIsNotNone(report['upstream']['fetch_error'])
        self.assertEqual(report['last_attempt']['ok'], False)
        self.ok(self.sb.run('sync', '--no-fetch'))

    def test_unsafe_catalog_and_symlinks_refused(self):
        self.setup_device('--agent', 'codex')
        cases = {
            'traversal': lambda r: self.sb.catalog_edit(
                r, lambda d: d['plugins'][0]['skills'].append('./skills/../scripts')),
            'nested': lambda r: self.sb.catalog_edit(
                r, lambda d: d['plugins'][0]['skills'].append('./skills')),
            'symlink-file': lambda r: (r / 'skills' / 'task-read' / 'link.md').symlink_to('/etc/hosts'),
            'symlink-skill': lambda r: ((r / 'skills' / 'evil').symlink_to(r / 'scripts'),
                                        add_skill_entry(r, 'evil')),
        }
        for label, change in cases.items():
            with self.subTest(label):
                head = self.sb.head()
                self.sb.publish(label, change)
                before = tree_snapshot(self.sb.codex)
                proc = self.ok(self.sb.run('sync'), 2)
                self.assertRegex(proc.stderr, r'(?i)invalid catalog skill path|symlink')
                self.assertEqual(tree_snapshot(self.sb.codex), before)
                self.assertEqual(self.sb.head(), head)
                self.sb.git(self.sb.author, 'revert', '--no-edit', 'HEAD')
                self.sb.git(self.sb.author, 'push', '--quiet')
                self.ok(self.sb.run('sync'))

    def test_status_distinguishes_revision_content_and_freshness(self):
        self.setup_device('--agent', 'codex')
        code, report, _ = self.sb.status()
        self.assertEqual(code, 0)
        dest = report['destinations'][0]
        self.assertEqual(dest['recorded_revision'], self.sb.head())
        self.assertEqual(report['checkout']['head'], self.sb.head())
        self.assertIsNotNone(report['upstream']['last_fetch'])

        # Local edit with matching recorded revision is still reported.
        (self.sb.codex / 'task-create' / 'SKILL.md').write_text('edited locally\n')
        shutil.rmtree(self.sb.codex / 'manage-inbox-notes')
        code, report, proc = self.sb.status()
        self.assertEqual(code, 2)
        skills = report['destinations'][0]['skills']
        self.assertEqual(skills['modified'], ['task-create'])
        self.assertEqual(skills['missing'], ['manage-inbox-notes'])
        self.assertEqual(report['destinations'][0]['recorded_revision'], self.sb.head())
        text = self.sb.run('status')
        self.assertEqual(text.returncode, 2)
        self.assertIn('modified', text.stdout)
        self.assertIn('local edits since last install', text.stdout)

        shutil.copytree(self.sb.checkout / 'skills' / 'task-create', self.sb.codex / 'task-create',
                        dirs_exist_ok=True)
        self.ok(self.sb.run('sync'))

        # Upstream changes are invisible until fetched, then reported as pending.
        def change(r):
            (r / 'skills' / 'task-read' / 'SKILL.md').write_text('---\nname: task-read\ndescription: v2\n---\n')
            add_skill(r, 'fresh-skill', 'tasks')
            self.sb.catalog_edit(r, lambda d: d['plugins'][0]['skills'].remove('./skills/task-list'))
            shutil.rmtree(r / 'skills' / 'task-list')
        self.sb.publish('drift', change)
        code, report, _ = self.sb.status()
        self.assertEqual((code, report['upstream']['behind']), (0, 0))
        code, report, _ = self.sb.status('--fetch')
        self.assertEqual(code, 3)
        self.assertEqual(report['upstream']['behind'], 1)
        self.assertEqual(report['upstream']['new_skills'], ['fresh-skill'])
        self.ok(self.sb.run('sync'))
        code, report, _ = self.sb.status()
        self.assertEqual(code, 0, report)
        skills = report['destinations'][0]['skills']
        self.assertEqual(skills['retired'], ['task-list'])
        self.assertIn('fresh-skill', skills['current'])
        self.assertTrue((self.sb.codex / 'task-list' / 'SKILL.md').is_file(), 'retired skill retained')
        self.assertIn('v2', (self.sb.codex / 'task-read' / 'SKILL.md').read_text())

        # Outdated: the checkout moves ahead of the installed copy without a sync.
        self.sb.publish('v3', lambda r: (r / 'skills' / 'task-read' / 'SKILL.md').write_text(
            '---\nname: task-read\ndescription: v3\n---\n'))
        self.sb.git(self.sb.checkout, 'pull', '--quiet', '--ff-only')
        code, report, _ = self.sb.status()
        self.assertEqual(code, 3)
        self.assertEqual(report['destinations'][0]['skills']['outdated'], ['task-read'])
        self.assertNotEqual(report['destinations'][0]['recorded_revision'], report['checkout']['head'])

    def test_dry_runs_write_nothing(self):
        fresh = Sandbox(self.tmp, 'fresh')
        before = tree_snapshot(self.tmp)
        out = self.ok(fresh.run('setup', '--agent', 'both', '--dry-run')).stdout
        self.assertIn('would install', out)
        self.assertEqual(tree_snapshot(self.tmp), before)

        self.setup_device('--agent', 'codex')
        self.sb.publish('update', lambda r: add_skill(r, 'later', 'tasks'))
        self.ok(self.sb.run('status', '--fetch'), 3)
        before = tree_snapshot(self.tmp)
        out = self.ok(self.sb.run('sync', '--dry-run')).stdout
        self.assertIn('would fast-forward', out)
        self.assertIn('would install later', out)
        self.assertEqual(tree_snapshot(self.tmp), before)

    def test_concurrent_sync_is_serialized(self):
        self.setup_device('--agent', 'codex')
        lock = self.sb.home / '.local' / 'state' / 'bruski-skills' / 'sync.lock'
        with open(lock, 'a') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            proc = self.ok(self.sb.run('sync'), 1)
        self.assertIn('Another skill sync is running', proc.stderr)
        self.ok(self.sb.run('sync'))

    def test_claude_marketplace_groups_are_not_duplicated(self):
        settings = self.sb.home / '.claude' / 'settings.json'
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({'enabledPlugins': {'tasks@bruski-claude-plugins': True,
                                                           'obsidian@bruski-claude-plugins': False,
                                                           'other@elsewhere': True}}))
        self.sb.claude.mkdir()
        shutil.copytree(self.sb.checkout / 'skills' / 'task-list', self.sb.claude / 'task-list')
        out = self.setup_device('--agent', 'claude', 'codex').stdout
        self.assertIn('marketplace: task-create, task-read', out)
        self.assertFalse((self.sb.claude / 'task-create').exists())
        self.assertTrue((self.sb.claude / 'manage-inbox-notes').is_dir(), 'disabled plugin -> standalone')
        self.assertTrue((self.sb.codex / 'task-create').is_dir(), 'Codex is unaffected')
        code, report, _ = self.sb.status()
        self.assertEqual(code, 0)
        claude = [d for d in report['destinations'] if d['key'] == 'claude'][0]
        self.assertEqual(claude['skills']['duplicate'], ['task-list'])
        self.assertIn('tasks@bruski-claude-plugins', claude['details']['task-create'])

    def test_scheduler_generation_in_temporary_home(self):
        self.setup_device('--agent', 'codex', '--no-sync')
        fake_bin = self.tmp / 'fakebin'
        fake_bin.mkdir()
        calls = self.tmp / 'calls.txt'
        for tool in ('launchctl', 'systemctl'):
            (fake_bin / tool).write_text(f'#!/bin/sh\necho "{tool} $*" >> "{calls}"\n')
            (fake_bin / tool).chmod(0o755)
        env = {'PATH': f'{fake_bin}:{os.environ.get("PATH", "")}'}

        out = self.ok(self.sb.run('schedule', 'install', '--platform', 'macos', '--interval', '30')).stdout
        self.assertIn('Not changing the live scheduler', out)
        self.assertFalse(calls.exists())
        plist_path = self.sb.home / 'Library' / 'LaunchAgents' / 'com.bruski-skills.sync.plist'
        plist = plistlib.loads(plist_path.read_bytes())
        self.assertEqual(plist['StartInterval'], 1800)
        self.assertTrue(plist['RunAtLoad'])
        self.assertEqual(plist['ProgramArguments'][-2:], ['sync', '--scheduled'])
        self.assertTrue(plist['StandardOutPath'].startswith(str(self.sb.home)))
        if shutil.which('plutil'):
            subprocess.run(['plutil', '-lint', str(plist_path)], check=True, stdout=subprocess.PIPE)
        self.ok(self.sb.run('schedule', 'install', '--platform', 'macos', '--interval', '30'))
        self.ok(self.sb.run('schedule', 'install', '--platform', 'macos', '--interval', '45'), 2)
        self.ok(self.sb.run('schedule', 'install', '--platform', 'macos', '--interval', '45', '--replace',
                            '--activate', env=env))
        self.assertIn(f'launchctl bootstrap gui/{os.getuid()} {plist_path}', calls.read_text())
        self.ok(self.sb.run('schedule', 'uninstall', '--platform', 'macos', '--deactivate', env=env))
        self.assertFalse(plist_path.exists())
        self.assertIn('launchctl bootout', calls.read_text())

        self.ok(self.sb.run('schedule', 'install', '--platform', 'linux', '--interval', '90'))
        unit_dir = self.sb.home / '.config' / 'systemd' / 'user'
        service = (unit_dir / 'bruski-skill-sync.service').read_text()
        timer = (unit_dir / 'bruski-skill-sync.timer').read_text()
        self.assertIn('Type=oneshot', service)
        self.assertRegex(service, r'ExecStart="[^"]+" "[^"]+skill-sync\.py" "--config" "[^"]+config\.json" '
                                  r'"sync" "--scheduled"')
        self.assertIn('OnStartupSec=2min', timer)
        self.assertIn('OnUnitActiveSec=90min', timer)
        if shutil.which('systemd-analyze'):
            subprocess.run(['systemd-analyze', '--user', 'verify', str(unit_dir / 'bruski-skill-sync.timer')],
                           check=True)
        self.ok(self.sb.run('schedule', 'uninstall', '--platform', 'linux', '--dry-run'))
        self.assertTrue((unit_dir / 'bruski-skill-sync.timer').exists())
        self.ok(self.sb.run('schedule', 'uninstall', '--platform', 'linux'))
        self.assertFalse((unit_dir / 'bruski-skill-sync.timer').exists())
        self.assertNotIn('systemctl', calls.read_text())

        proc = self.ok(self.sb.run('sync', '--scheduled'))
        log = (self.sb.home / '.local' / 'state' / 'bruski-skills' / 'sync.log').read_text()
        self.assertIn('scheduled sync', log)
        self.assertIn('Sync complete', log)
        self.assertIn('--- exit 0', log)


def add_skill_entry(root, name):
    path = root / '.claude-plugin' / 'marketplace.json'
    data = json.loads(path.read_text())
    data['plugins'][0]['skills'].append(f'./skills/{name}')
    path.write_text(json.dumps(data, indent=2) + '\n')


class SkillContentTests(unittest.TestCase):
    """Frontmatter checks equivalent to the skill-creator validator (no PyYAML needed)."""

    def test_catalog_skills_have_valid_frontmatter(self):
        catalog = json.loads((REPO / '.claude-plugin' / 'marketplace.json').read_text())
        groups = {p['name']: p['skills'] for p in catalog['plugins']}
        self.assertIn('documents', groups)
        self.assertEqual(groups['writing'], ['./skills/collaborative-writing'])
        for path in [s for skills in groups.values() for s in skills]:
            folder = REPO / path
            text = (folder / 'SKILL.md').read_text()
            match = re.match(r'^---\n(.*?)\n---', text, re.DOTALL)
            self.assertIsNotNone(match, path)
            fields = dict(re.findall(r'^([a-z-]+):\s*(.*)$', match.group(1), re.M))
            self.assertEqual(fields.get('name'), folder.name)
            description = fields.get('description', '')
            self.assertTrue(0 < len(description) <= 1024, path)

    def test_collaborative_writing_is_portable(self):
        folder = REPO / 'skills' / 'collaborative-writing'
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['SKILL.md'])
        text = (folder / 'SKILL.md').read_text()
        header = re.match(r'^---\n(.*?)\n---', text, re.DOTALL).group(1)
        self.assertEqual(sorted(re.findall(r'^([a-z-]+):', header, re.M)), ['description', 'name'])
        self.assertNotRegex(text, r'/Users/|~/\.|\$skill|/plugin ')


if __name__ == '__main__':
    unittest.main()
