"""Independent Codex acceptance regressions found during review."""
import json
import os
from pathlib import Path
import plistlib
import shutil
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import bruski_skills as bs
from test_skill_sync import Base, tree_snapshot


class AcceptanceTests(Base):
    def test_replacement_failure_restores_old_skill(self):
        target = self.tmp / 'installed'
        skill = target / 'example'
        skill.mkdir(parents=True)
        (skill / 'SKILL.md').write_text('original')
        real_rename = os.rename
        calls = []

        def fail_replacement(src, dst):
            calls.append((src, dst))
            if len(calls) == 2:
                raise OSError('injected replacement failure')
            return real_rename(src, dst)

        with patch.object(bs.os, 'rename', side_effect=fail_replacement):
            with self.assertRaises(OSError):
                bs._write_skill(target, 'example', {'SKILL.md': bs.SkillFile(b'new')})
        self.assertEqual((skill / 'SKILL.md').read_text(), 'original')

    def test_failed_rollback_keeps_original_backup(self):
        target = self.tmp / 'installed'
        skill = target / 'example'
        skill.mkdir(parents=True)
        (skill / 'SKILL.md').write_text('original')
        real_rename = os.rename
        calls = []

        def fail_after_backup(src, dst):
            calls.append((src, dst))
            if len(calls) > 1:
                raise OSError('injected replacement and rollback failure')
            return real_rename(src, dst)

        with patch.object(bs.os, 'rename', side_effect=fail_after_backup):
            with self.assertRaisesRegex(bs.SkillError, 'original skill is kept at'):
                bs._write_skill(target, 'example', {'SKILL.md': bs.SkillFile(b'new')})
        backups = list(target.glob('.bruski-staging-*/example.old/SKILL.md'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), 'original')

    def test_project_only_claude_plugin_does_not_hide_global_skill(self):
        folder = self.sb.home / '.claude' / 'plugins'
        folder.mkdir(parents=True)
        (folder / 'installed_plugins.json').write_text(json.dumps({
            'version': 2, 'plugins': {'writing@bruski-claude-plugins': [
                {'scope': 'project', 'projectPath': '/different/project'}]}}))
        self.ok(self.sb.run('setup', '--agent', 'claude', '--group', 'writing'))
        self.assertTrue((self.sb.claude / 'collaborative-writing' / 'SKILL.md').is_file())

    def test_conflict_takes_priority_over_later_missing_destination(self):
        self.ok(self.sb.run('setup', '--agent', 'both', '--group', 'tasks'))
        (self.sb.codex / 'task-create' / 'SKILL.md').write_text('local modification')
        shutil.rmtree(self.sb.claude / 'task-list')
        code, report, _ = self.sb.status()
        self.assertEqual(code, 2)
        self.assertEqual(report['result'], 'conflict')

    def test_requested_fetch_failure_has_error_exit(self):
        self.ok(self.sb.run('setup', '--agent', 'codex', '--group', 'writing'))
        self.sb.remote.rename(self.sb.remote.with_suffix('.offline'))
        code, report, _ = self.sb.status('--fetch')
        self.assertEqual(code, 1)
        self.assertTrue(report['upstream']['fetch_error'])
        self.assertEqual(report['result'], 'error')

    def test_scheduled_dry_run_writes_nothing(self):
        self.ok(self.sb.run('setup', '--agent', 'codex', '--group', 'writing'))
        shutil.rmtree(self.sb.codex / 'collaborative-writing')
        before = tree_snapshot(self.sb.home)
        self.ok(self.sb.run('sync', '--no-fetch', '--dry-run', '--scheduled'))
        self.assertEqual(tree_snapshot(self.sb.home), before)

    def test_scheduler_preserves_custom_config_and_state_locations(self):
        custom = {'XDG_CONFIG_HOME': str(self.sb.home / 'config with spaces'),
                  'XDG_STATE_HOME': str(self.sb.home / 'state with spaces')}
        self.ok(self.sb.run('setup', '--agent', 'codex', '--group', 'writing', env=custom))
        out = self.ok(self.sb.run('schedule', 'show', '--platform', 'macos', env=custom)).stdout
        start = out.index('<?xml')
        end = out.index('</plist>') + len('</plist>')
        data = plistlib.loads(out[start:end].encode())
        self.assertEqual(data['EnvironmentVariables'].get('XDG_STATE_HOME'), custom['XDG_STATE_HOME'])
        config = str(Path(custom['XDG_CONFIG_HOME']) / 'bruski-skills' / 'config.json')
        args = data['ProgramArguments']
        self.assertIn('--config', args)
        self.assertEqual(args[args.index('--config') + 1], config)

    def test_predictable_manifest_temp_symlink_cannot_overwrite_other_file(self):
        target = self.tmp / 'installed'
        target.mkdir()
        unrelated = self.tmp / 'unrelated.txt'
        unrelated.write_text('keep me')
        (target / (bs.MARKER + '.tmp')).symlink_to(unrelated)
        try:
            bs.write_manifest(target, {}, {})
        except bs.SkillError:
            pass
        self.assertEqual(unrelated.read_text(), 'keep me')
