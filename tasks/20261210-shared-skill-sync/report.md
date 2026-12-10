# Shared skill distribution — Report

**Status**: Complete
**Created**: 2026-12-10
**Last Updated**: 2026-12-10
**Completed**: 2026-12-10
**Pull Request**: https://github.com/sizhewang25/bruski-claude-plugins/pull/4

## Summary

Plan written for Claude Code implementation and independent Codex acceptance.
Claude Code (Opus 5.5, high) implemented the plan. Codex independently reviewed,
tested and hardened the implementation, then opened PR #4 against upstream main
from bruceeewong's fork. The PR remains open for review.

## Findings

The existing copy installer lives on an unmerged branch. The new branch starts
from current main and carries forward that installer and its agent instructions.
Main's documents plugin remains included. Claude Code 2.1.337 successfully ran
the availability check with canonical model claude-opus-5-5 and --effort high.

### Implementation (Claude Code)

- `scripts/bruski_skills.py`: shared standard-library engine. Validates the
  catalog (only `./skills/<name>` paths), reads skills from the working tree
  or from a Git revision (only committed content; symlinks and submodules
  rejected), and checks every destination before writing anything. Skills are
  replaced by renaming staged folders. Each destination's manifest
  (`.bruski-skills.json`) keeps the legacy `skill -> {file: sha256}` layout
  and adds a reserved `_bruski` metadata key (revision, time, source). Older
  manifests and installers stay compatible. `.DS_Store`, `__pycache__` and
  `*.pyc` are ignored when comparing content.
- `scripts/install-skills.py`: same CLI (`--agent claude|codex|both`,
  `--group`, `--dry-run`), now built on the engine. Identical copies are left
  alone, and user-scope Claude marketplace groups are skipped for
  `~/.claude/skills`.
- `scripts/skill-sync.py`: `setup`, `sync`, `status` and `schedule`.
  - Device configuration lives in `~/.config/bruski-skills/config.json`;
    state, lock and logs in `~/.local/state/bruski-skills/`. Both honor the
    XDG variables.
  - Groups default to `"all"`, which is resolved at each sync so future groups
    are included. An explicit selection stays as given.
  - OpenClaw needs an explicit `NAME=SKILLS_DIR` per profile.
  - `sync` refuses a dirty or diverged checkout, an unreachable remote,
    conflicts and unsafe content before fast-forwarding. It records the
    revision only after a destination succeeds.
  - `status` reports checkout, upstream ahead/behind, last fetch, upstream
    additions, the recorded revision and content-hash classification. It
    offers `--json` and `--fetch`; exit codes are 0/1/2/3.
  - `schedule` generates a launchd plist or systemd user service+timer. It
    only changes the live scheduler with `--activate`/`--deactivate`.
- `skills/collaborative-writing/SKILL.md` in the new `writing` group. It is
  portable (name/description only), cites Addy Osmani's "Good writing, with or
  without an agent" as a paraphrased source, and passes skill-creator's
  `quick_validate.py`. Codex later added the "honor the requested output shape"
  paragraph.
- README and AGENTS.md cover bootstrap, OpenClaw profiles, updates, refresh,
  offline limits, conflicts, scheduling, standalone versus marketplace, and
  adding skills and groups.
- `tests/test_skill_sync.py`: 21 subprocess CLI tests using a temporary HOME,
  a local bare remote and device clones. The suite also includes Codex's
  `tests/test_acceptance.py` (8 tests at last run). All 29 pass on Python
  3.14.6 and on macOS system Python 3.9.6.

### Codex acceptance regressions fixed during implementation

Codex added `tests/test_acceptance.py` while implementation was in progress.
Fixes made in response:
- Status severity: a conflict now outranks updates found in a later destination.
- A failed `status --fetch` now exits 1 with result `error`.
- `sync --scheduled --dry-run` previously ran a real sync; it now stays a dry run.
- Scheduler jobs keep a custom config path and `XDG_STATE_HOME`.
- Project-scope Claude plugins no longer hide user-level standalone skills.
- Manifest, config and state are written through unique temporary files.
- A failed replacement restores the previous skill. Codex further hardened the
  case where the restore also fails.

### Writing scenario (implementer self-check)

Input: Chinese dictated notes about unifying agent skills on three computers.
Manual copying had been forgotten, an outdated Claude copy produced wrongly
formatted task documents, and a Git and sync script fixed it. The author wanted
a short post for colleagues. Following the skill: reader = colleagues who use
several agents; claim = skills should be published from one repository like
code, not copied by hand. The material was enough for a short post, so it
went straight to drafting with no interview. The draft stayed in Chinese at
post length. Placeholders replaced the missing facts (how outdated the copy
was, whether to link the repository). The final check removed two details the
first draft had added without support: "排查了半天" (spent ages debugging) and
naming Codex. The scenario artifacts are in `/tmp/cw-scenario/` and are not
committed. This is a self-check by the implementer, not independent evidence.

### Independent acceptance (Codex)

Codex reviewed the engine, CLI, catalog, skill, documentation and test changes,
added eight regression cases, and reran all 29 tests successfully on the final
code with Python 3.14.6. Claude also passed the full final 29-test suite on Python
3.9.6; Codex reran the updated marketplace regression on 3.9.6. Python 3.9 syntax
parsing, `git diff --check`, and skill-creator's validator all passed. The
validator ran through an isolated `uv run --with pyyaml` environment.

Three fresh writing scenarios used Claude Opus 5.5 high with the skill supplied
and tools disabled: sufficient Chinese notes produced a short post directly;
missing personal material produced questions without invented experiences;
technical uncertainty and genre were preserved. The single-sentence case first
added unnecessary editing commentary. Codex tightened the output-shape rule and
retested it successfully: one sentence, no commentary or invented details.
These are observed scenario checks, not a guarantee of all future model outputs.

The restore-failure regression also verifies that when both replacement and
rollback fail, the original remains in staging and its recovery path is reported.
The PDF and upstream Todoist skills are unchanged from main.

## Conclusions

Implementation is complete and the local tests pass. No real skill installs,
scheduler activation, agent configuration changes or authentication occurred;
all tests use temporary homes and local remotes. Independent acceptance passed,
and PR #4 delivers the implementation and plan. Rollout to devices and live
scheduler activation are outside this PR's acceptance scope. The PR was not merged.

Known limits:
- `skill-sync.py` needs POSIX file locking, so it runs on macOS and Linux only.
- Background fetches need non-interactive Git credentials.
- `sync --dry-run` previews against the last fetch and does not fetch.
- OpenClaw skills directories must be supplied by the user. The tool does not
  edit `skills.load.extraDirs`.
- Claude marketplace detection reads only user-level `settings.json` and
  `installed_plugins.json`.
- systemd units were checked structurally; `systemd-analyze` is not available
  on this macOS host.
- Skill-creator's validator rejects the `compatibility` frontmatter key that
  already exists in upstream `todoist-cli` and `md-to-pdf`. That key is part of
  the Agent Skills spec; both files were left unchanged.
