# Shared skill distribution — Lessons

## 2026-12-10

Check the remote main branch before planning from a local checkout: a local
installation workflow can be unmerged while main has gained additional plugins.
Keep those upstream additions when carrying the workflow forward.

Install from the committed Git revision, not the working tree. That keeps
ignored files such as `__pycache__` and `.DS_Store` out of installed copies. It
also lets a dry run preview the fetched upstream without touching the checkout.
Running `git status` with `GIT_OPTIONAL_LOCKS=0` keeps even the index unchanged.

Any option that changes behaviour, such as `--dry-run`, has to be honoured on
every code path. The scheduled-sync wrapper silently dropped `--dry-run` until
an independent acceptance test caught it.

Severity has to combine across destinations. Assigning "updates" after
"conflict" downgraded the overall status. Rank results explicitly rather than
comparing exit-code numbers.

Scheduled jobs do not inherit the shell environment. Pass the resolved config
path and any non-default state location explicitly in the generated unit.

Claude marketplace plugins can be installed per project. Only user-scope
installs or user settings should suppress a user-level standalone copy.
