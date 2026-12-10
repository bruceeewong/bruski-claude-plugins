# Shared skill distribution and collaborative writing — Plan

## Background

Bruski wants one source of portable skills across multiple devices running Codex,
Claude Code, and OpenClaw. New skills should arrive through one repeatable update
operation, with visible versions and protection for local edits. This task also
adds the collaborative writing workflow agreed in conversation.

## Context

- Repository: sizhewang25/bruski-claude-plugins; flat skills/ source and
  .claude-plugin/marketplace.json as the single group catalog.
- Start from origin/main (ca8ed82). Carry forward the existing unmerged copy
  installer and agent instructions from codex/cross-agent-install. Preserve main's
  documents/md-to-pdf plugin and its platform/dependency documentation.
- Implementation is delegated to Claude Code, claude-opus-5-5, effort high.
  Codex independently reviews and validates before opening the PR.

## Goals and acceptance criteria

1. Add skills/collaborative-writing/SKILL.md in a writing group. Support ideas,
   dictated notes, and existing drafts in the user's language. Identify audience
   and claim, inventory authentic material, ask focused questions when needed,
   draft/restructure, then check evidence, reasoning, and voice. Never fabricate
   the author's experiences or beliefs. Avoid unnecessary interviews when
   material suffices. Preserve genre and user scope. Include source attribution
   without copying the article wholesale. Keep this skill portable.
2. Provide a documented Python 3.9+ entrypoint with setup, sync, and status.
   Persist each device's checkout, agents, group selection, and explicit OpenClaw
   profile/state locations. Preserve the old installer interface. Default all
   groups must include future groups; explicit group selections stay selective.
3. Support Codex (~/.agents/skills), Claude (~/.claude/skills), and OpenClaw
   (explicit profile-specific managed skills directories or equivalent supported
   configuration). Do not guess that every OpenClaw installation uses ~/.openclaw.
   Avoid duplicate Claude standalone skills for groups enabled via this marketplace;
   explain marketplace-managed groups and their separate update route.
4. Sync fast-forwards a clean checkout from its configured upstream, then
   preflights all selected destinations before installing. Conflicting local
   edits, symlinks, invalid catalog paths, dirty/diverged checkouts, and offline
   fetch failures fail clearly without overwriting installed skills. Keep removed
   skills for manual review. Repeated setup/sync is safe. Dry-run causes no writes.
5. Status distinguishes checkout version, recorded installation revision, actual
   installed content, missing/new/changed/retired skills, and freshness of the
   upstream information. A matching revision alone must not hide local edits.
   Output actionable per-agent/profile results and exit codes; JSON is useful.
6. Offer opt-in scheduled sync (macOS launchd; Linux systemd user timer or a
   documented equivalent). Include login/startup behavior, interval, logs,
   uninstall, and manual sync. Generate/validate integration in temporary homes;
   do not enable a real scheduler or install skills in this user's home in this PR.
7. Document new-device bootstrap, updates, refresh behavior, offline limits,
   conflict resolution, and onboarding additional devices. Preserve standalone
   versus marketplace choice. No credentials or machine-specific absolute paths
   in committed configuration. No overwriting unrelated agent configuration.

## Approach

Implement the smallest standard-library solution that reuses the copy installer
and manifest rather than adding a service. Keep provider setup outside the skill.
Persist sync state outside the Git checkout. Validate all destinations before
mutations and serialize concurrent sync attempts. Record the applied revision
only after a successful installation. Commit the plan before delegation; leave
implementation changes uncommitted for independent review.

## Verification

Use temporary homes, fake OpenClaw profiles, local bare Git remotes and subprocess
CLI tests. Cover new skill/group discovery, selected groups, two profiles,
idempotence, conflicts preserving other destinations, symlinks/path traversal,
offline/dirty/diverged checkouts, version/content drift, dry-run and scheduler
generation. Validate the skill frontmatter and run a realistic writing scenario.
Codex reviews the full diff and independently runs acceptance checks. Open a PR
against main and report evidence and any limits; do not merge it.

## Boundaries

Repository changes and local isolated tests are authorized. Remote-device rollout,
real scheduler activation, marketplace migration, account authentication and PR
merge are outside this implementation. Automatic matching makes a skill
available; it does not guarantee invocation on every writing task.
