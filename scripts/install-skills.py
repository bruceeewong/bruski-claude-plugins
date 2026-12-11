#!/usr/bin/env python3
"""Copy this repository's skills into user-level Claude/Codex skill directories.

One-shot installer that copies from the current working tree. For per-device
setup, scheduled updates, OpenClaw profiles, and status, use skill-sync.py.
"""
import argparse
from pathlib import Path
import sys

import bruski_skills as bs

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--agent', required=True, choices=['claude', 'codex', 'both'])
    parser.add_argument('--group', nargs='+', help='Marketplace groups; default: all')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    source = bs.WorkingTreeSource(ROOT)
    marketplace, groups = bs.parse_catalog(source.catalog())
    unknown = [g for g in (args.group or []) if g not in groups]
    if unknown:
        parser.error('Unknown groups: ' + ', '.join(sorted(unknown)))
    marketplace, groups, wanted, owners, files = bs.load_selected(source, args.group)

    home = Path.home()
    targets = bs.standard_destinations(home)
    agents = list(targets) if args.agent == 'both' else [args.agent]
    dests = []
    for agent in agents:
        excluded = bs.claude_exclusions(home, marketplace, owners) if agent == 'claude' else {}
        dests.append(bs.Destination(agent, agent, targets[agent], excluded))

    # Preflight every destination before copying any skills.
    plans = bs.preflight(dests, wanted, files)
    for plan in plans:
        for state in plan.states:
            dest = plan.dest.path / state.name
            if state.label in bs.PENDING:
                print(f'{"Would copy" if args.dry_run else "Copy"}: {state.name} -> {dest}')
            elif state.label == bs.CURRENT:
                print(f'Up to date: {state.name} -> {dest}')
            elif state.label in (bs.MARKETPLACE, bs.DUPLICATE):
                print(f'Skip ({state.label}): {state.name} -> {dest}: {state.detail}')
            elif state.label == bs.RETIRED:
                print(f'Retained ({state.detail}): {dest}')
    if args.dry_run:
        print('Preview complete.')
        return
    meta = {'format': 2, 'revision': source.revision, 'dirty': source.dirty,
            'source': 'install-skills.py', 'groups': args.group or 'all'}
    bs.apply(plans, files, meta, log=lambda _msg: None)
    print('Installed. Skills are available on the next turn; restart the agent if needed.')


if __name__ == '__main__':
    try:
        main()
    except bs.RefusedError as exc:
        print(f'Installation refused: {exc}', file=sys.stderr)
        sys.exit(2)
    except (bs.SkillError, OSError, ValueError) as exc:
        print(f'Installation failed: {exc}', file=sys.stderr)
        sys.exit(1)
