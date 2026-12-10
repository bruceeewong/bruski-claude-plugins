# Instructions for agents working with this repository

Read README.md first. This repository distributes the same `skills/` source to
Codex, Claude Code and OpenClaw. Keep skills portable and keep provider-specific
setup in installation documentation.

When asked to install, update or check skills from this repository:

1. Identify the requested agents: `codex`, `claude`, `openclaw` (or `both` for
   Codex and Claude). If the user only names the current agent, use that agent.
   Install all groups unless the user selects specific ones; leaving groups
   unselected also includes groups added later.
2. For OpenClaw, ask for each profile's skills directory unless the user has
   given it. Do not guess a location such as `~/.openclaw`.
3. Preview, then apply (Python 3.9+, macOS or Linux):
   `python3 scripts/skill-sync.py setup --agent <agents> [--openclaw-profile NAME=DIR] [--group ...] --dry-run`,
   then the same command without `--dry-run`. On a device that is already set up,
   use `python3 scripts/skill-sync.py sync` and `status`. The one-shot
   `python3 scripts/install-skills.py --agent <claude|codex|both>` remains supported.
4. Preserve existing local changes. If a command reports a conflict, dirty or
   diverged checkout, explain the paths and resolve them with the user; do not
   bypass the check or delete files.
5. Report installed skills, destinations, `status` results, and missing external
   dependencies. Todoist requires the `td` CLI and separate user authentication.
   Do not initiate authentication unless requested.
6. Scheduled sync is opt-in. Only run `schedule install --activate` (or
   `uninstall --deactivate`) when the user asks for it.

Use `.claude-plugin/marketplace.json` as the single source for skill groups.
Do not edit the generated upstream Todoist skill merely to change installation.
Do not install duplicate standalone Claude skills when the same skills are
already enabled through its marketplace plugin; the scripts detect user-scope
plugins and skip them for `~/.claude/skills`. Do not edit agent configuration
files to install skills.

Removed or deselected skills are retained locally and reported as `retired`;
report them for manual review rather than deleting them automatically.
Run `python3 -m unittest discover -s tests` after changing scripts or the catalog.
