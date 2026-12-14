# bruski-claude-plugins

Shared skills for Codex, Claude Code and OpenClaw. One `skills/` source in Git is
copied into each agent's skill folder on every device. `scripts/skill-sync.py`
remembers each device's choices, so adding a skill is one commit and push; other
devices receive it on their next sync. Claude Code marketplace installation
remains available as an alternative for Claude.

Requirements: Git and Python 3.9+ (standard library only). `skill-sync.py` runs on
macOS and Linux; the one-shot `install-skills.py` also works elsewhere.

## Set up a new device

```bash
git clone https://github.com/sizhewang25/bruski-claude-plugins.git
cd bruski-claude-plugins
python3 scripts/skill-sync.py setup --agent codex claude --dry-run   # preview, writes nothing
python3 scripts/skill-sync.py setup --agent codex claude
python3 scripts/skill-sync.py status
```

`setup` records the checkout, agents, group selection and OpenClaw profiles in
`~/.config/bruski-skills/config.json` (outside the repository), then runs a first
sync. Running it again is safe; rerun it whenever you want to change the choices.

| Option | Meaning |
|---|---|
| `--agent codex claude openclaw` | Agents on this device (`both` = Codex + Claude). |
| `--openclaw-profile NAME=SKILLS_DIR` | One OpenClaw profile's skills folder; repeat for several profiles. Implies `openclaw`. |
| `--group tasks writing` | Install only these groups. Omit it to install **all groups, including groups added later**. |
| `--checkout PATH` | Use a different checkout (default: the one containing the script). |
| `--no-sync` / `--no-fetch` / `--dry-run` | Save only / install the local checkout without fetching / preview. |

Destinations:

| Agent | Skills folder |
|---|---|
| Codex | `~/.agents/skills/<skill>/` |
| Claude Code | `~/.claude/skills/<skill>/` |
| OpenClaw | The folder you pass for each profile |

### OpenClaw profiles

OpenClaw locations differ between installations and profiles, so the tool never
assumes `~/.openclaw`. For each profile, pass a skills folder that profile already
loads: either its managed skills folder inside the profile's state directory, or
a folder you have listed in that profile's `skills.load.extraDirs`. Check your
OpenClaw configuration or documentation for the exact path. The folder must
exist, or its parent must. This tool writes only skill folders and its manifest.
It never edits OpenClaw, Claude or Codex configuration; also check any per-agent
skill allowlist in OpenClaw.

```bash
python3 scripts/skill-sync.py setup --agent codex claude \
  --openclaw-profile main=/path/to/main-profile/skills \
  --openclaw-profile work=/path/to/work-profile/skills
```

## Publish and receive skills

1. Add or edit a skill under `skills/<name>/` and list it in
   `.claude-plugin/marketplace.json` (see [Adding a skill](#adding-a-skill-or-group)).
2. Commit and push.
3. Each device runs `python3 scripts/skill-sync.py sync`, or waits for its scheduled sync.

`sync` does the following, in order:

1. Takes a per-device lock, so concurrent runs cannot interleave.
2. Refuses if the checkout has uncommitted or untracked changes.
3. Fetches the branch's configured upstream. If the fetch fails (offline, no
   credentials), it stops without changing anything.
4. Refuses if the checkout has diverged from upstream. A checkout that is only
   ahead installs its local HEAD and reminds you to push.
5. Reads the catalog and skills **as committed** at the target revision, then
   checks every destination before writing anything.
6. Fast-forwards the checkout, stages each changed skill and renames it into place.
   If replacement fails, it restores the old folder. If restoration also fails,
   the original is kept in a staging folder and its recovery path is reported.
7. Records the revision in each destination's manifest only after that
   destination succeeds, and in the device state after every destination succeeds.

`sync --dry-run` performs no fetch and writes nothing. It previews against the
upstream as of the last fetch, and reports how old that information is.

### Refresh behaviour

Installed copies work without the checkout. New or changed skills are usually
discovered on the agent's next turn or session. Codex and OpenClaw watch their
skill folders, and Claude Code loads `~/.claude/skills` when a session starts.
If a skill does not appear, start a new session or restart the agent. A skill
being installed means it is *available*. The agent still decides whether to use
it for a given request, based on its description.

## Status

```bash
python3 scripts/skill-sync.py status            # offline, fast
python3 scripts/skill-sync.py status --fetch    # refresh upstream information first
python3 scripts/skill-sync.py status --json     # machine-readable
```

Status reports these separately:

- **Checkout version:** branch, HEAD and catalog version, plus a warning for
  uncommitted changes.
- **Upstream:** how far ahead or behind the checkout is, when upstream was last
  fetched, and which skills upstream adds that are not here yet.
- **Recorded install:** the revision recorded in each destination's manifest,
  and when it was installed.
- **Installed content:** every file is hashed and compared with the checkout, so
  a matching recorded revision cannot hide a local edit.

| Label | Meaning | Next step |
|---|---|---|
| `current` | Same content as the checkout | none |
| `new` | Selected but not installed yet | `sync` |
| `missing` | Previously installed, then deleted | `sync` reinstalls it |
| `outdated` | Unmodified older copy | `sync` |
| `modified` | Edited since this tool installed it | see [Conflicts](#conflicts-and-recovery) |
| `unmanaged` | A copy this tool did not install, with different content | see Conflicts |
| `invalid` | A symlink, a file, or a folder containing symlinks | see Conflicts |
| `retired` | Installed earlier, now deselected or removed from the catalog | kept for manual review; delete it yourself if unwanted |
| `marketplace` | Provided by an enabled Claude plugin of this marketplace | update through `/plugin` |
| `duplicate` | Marketplace plugin enabled **and** a standalone copy present | remove one of the two |

Exit codes are the same for every command: `0` in sync; `1` error (Git, offline,
dirty or diverged checkout, configuration, lock, or a requested `--fetch` that
failed); `2` refused or conflicts found, with nothing changed; `3` (`status` only)
updates available.

## Scheduled sync (optional)

```bash
python3 scripts/skill-sync.py schedule show                 # print the generated job
python3 scripts/skill-sync.py schedule install --interval 60 --activate
python3 scripts/skill-sync.py schedule uninstall --deactivate
```

- **macOS:** a launchd agent, `~/Library/LaunchAgents/com.bruski-skills.sync.plist`,
  runs at login (`RunAtLoad`) and every `--interval` minutes.
- **Linux:** a systemd user service and timer,
  `~/.config/systemd/user/bruski-skill-sync.{service,timer}`, runs 2 minutes after
  the user manager starts (normally at login) and every interval after that. User
  timers stop when you log out unless you enable lingering with
  `loginctl enable-linger`. Elsewhere, run `sync` from cron or by hand.
- **Activation:** without `--activate`, `install` only writes the file and prints
  the `launchctl`/`systemctl` commands, and `uninstall` without `--deactivate`
  removes the file without unloading the job. `install` refuses to overwrite a
  differing job file unless you pass `--replace`.
- **Logs:** `~/.local/state/bruski-skills/sync.log`, rotated at 1 MB to
  `sync.log.1`. On macOS, `launchd.log` sits alongside it; on Linux, also see
  `journalctl --user -u bruski-skill-sync`.
- **Run now:** `python3 scripts/skill-sync.py sync`. The scheduled job uses the
  interpreter that ran `schedule install`, unless you choose another with `--python`.
- **Background fetches:** these cannot prompt for credentials (`GIT_TERMINAL_PROMPT=0`,
  SSH `BatchMode`). A private repository needs a credential helper or SSH key that
  works without interaction; otherwise the log shows a fetch error and nothing changes.

## Conflicts and recovery

Nothing is overwritten unless it still matches what this tool last installed.
When `sync` refuses, it lists every problem across all destinations and changes none of them.

- **`modified` or `unmanaged` skill:** to keep your edit, copy it into the
  checkout, commit and push, then sync. To discard it, move the folder aside
  (for example `mv ~/.agents/skills/task-read ~/task-read.local`), then sync.
  There is no force option.
- **`invalid` (symlink):** replace the link with a real folder, or remove it,
  then sync. Skills containing symlinks, and catalog paths outside
  `./skills/<name>`, are rejected in the repository too.
- **Dirty checkout:** commit, stash or discard the listed changes.
- **Diverged checkout:** rebase onto upstream (or reset it), then sync.
- **Offline:** `sync` fails and leaves everything as it was. The scheduler
  retries at the next interval. `sync --no-fetch` installs what the checkout
  already has, and `status` shows when upstream was last fetched.
- **Another sync is running:** wait and retry. The lock is released when the
  other process exits.
- **Removed skills:** these stay installed and appear as `retired`; delete them manually.

## Claude Code: standalone or marketplace

Choose one installation method per Claude skill group. Groups enabled as Claude
plugins from this marketplace at user scope (for example `tasks@bruski-claude-plugins`) are
detected from Claude's settings. They are skipped for `~/.claude/skills` and
shown as `marketplace`; Codex and OpenClaw still receive them. Marketplace
plugins update separately:

```text
/plugin marketplace add sizhewang25/bruski-claude-plugins
/plugin install tasks@bruski-claude-plugins
/plugin marketplace update bruski-claude-plugins
/plugin update tasks@bruski-claude-plugins
```

If both a plugin and a standalone copy exist, `status` shows `duplicate`.
Uninstall the plugin or delete the standalone folder. To move a group from the
marketplace to standalone, uninstall the plugin, then run `sync`.

## One-shot installer

The original interface still works. It copies from the working tree, with the
same conflict and symlink protection, and writes manifests compatible with
`skill-sync.py`:

```bash
python3 scripts/install-skills.py --agent both --dry-run
python3 scripts/install-skills.py --agent codex --group tasks obsidian
```

It does not fetch, record device settings, or support OpenClaw. To update with
it, run `git pull --ff-only`, then rerun it with the same choices.

## Plugins

| Plugin | Skills | Description |
|---|---|---|
| `tasks` | `task-create`, `task-read`, `task-update`, `task-list`, `task-complete`, `task-discard` | Task documentation workflow (plan/todo/report/lesson) |
| `obsidian` | `brain-find`, `manage-inbox-notes`, `meeting-transcription` | Find any note or diary in the Bruski Brain vault from anywhere (vault path saved per device in `~/.config/bruski-skills/brain-vault.json`); process and distribute inbox notes into the knowledge base; transcribe meeting recordings locally (Whisper) into transcript + summary notes |
| `todoist` | `todoist-cli` | Manage Todoist via the `td` CLI (requires `npm install -g @doist/todoist-cli` and `td auth login`) |
| `documents` | `md-to-pdf` | Markdown → styled PDF via headless Chrome (**macOS only; requires Google Chrome** and python3 ≥ 3.9; Python deps self-install into `~/Library/Caches/md-to-pdf/`) |
| `writing` | `collaborative-writing` | Turn the author's ideas, dictated notes or drafts into clear, evidence-backed writing in their own voice |
| `projects` | `project-gantt` | Multi-project Gantt in the Obsidian vault: schedule review, delay cascades, Todoist sync (python3; Dataview with JS queries; ships the `gantt-window.js` renderer in `assets/`) |

Installing a skill does not install external tools or transfer credentials.
`skills/todoist-cli/SKILL.md` is generated by Doist (MIT) via `td skill install claude-code`; to refresh it after a CLI update, copy `~/.claude/skills/todoist-cli/SKILL.md` back into the repo.

## Adding a skill or group

1. Create `skills/<skill-name>/SKILL.md` with `name` and `description`
   frontmatter. Use lowercase hyphenated names and real files only (no symlinks).
2. Add the skill to a group in `.claude-plugin/marketplace.json`. This file is
   the single source for groups:
   ```json
   {
     "name": "<group>",
     "description": "...",
     "source": "./",
     "strict": false,
     "skills": ["./skills/<skill-name>"]
   }
   ```
3. Run `python3 -m unittest discover -s tests`, then commit and push.
4. Devices that selected all groups receive new groups automatically. Devices
   with an explicit `--group` list need `setup` rerun to include a new group.

## Repo layout

```
.
├── .claude-plugin/marketplace.json  # marketplace + group definitions
├── skills/<skill-name>/SKILL.md      # flat directory of all skills
├── scripts/skill-sync.py             # per-device setup / sync / status / schedule
├── scripts/install-skills.py         # one-shot copy installer (original interface)
├── scripts/bruski_skills.py          # shared copy, manifest and conflict engine
├── tests/                            # isolated CLI integration tests
├── AGENTS.md / CLAUDE.md             # instructions for agents working in this repo
└── tasks/                            # task documentation
```
