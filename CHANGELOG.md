# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). From 1.0.0
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The [roadmap](https://github.com/enterprise-r/wl/issues/1) takes it from here.

## 0.2.0 - 202612.26

Battle tested: every multi-step command acts on the commits it inspected, and a fault at any
step leaves work intact with a way forward. Needs git 2.45 or newer and gh 2.49 or newer. On an
older git, commands that act exit 2 and inspection commands still run.

- **What a command acts on:** refs are read by full name, so a tag cannot shadow a branch.
  `close` and `prune` delete `origin/<w>` only while it is still at the commit fetched, and
  drop a stale tracking ref once it is gone. A local branch is deleted only while still at the
  tip inspected; one that gained commits is kept. `branch` fetches before `BIN=1` discards.
- **Landing:** `close` refuses, dry run included, while local `main` has commits of its own,
  and closes the pull request and its issues before switching to `main`. It reads only pull
  requests based on `main`. A later comment no longer hides requested changes.
- **Sync:** a diverged `up --apply` keeps a colliding untracked file and says `<w> blocked`.
  Leaving a landed workline stays on it while local `main` has commits of its own. Joining a
  local workline that is behind `origin/<w>` moves and switches it in one step, and tracks
  `origin/<w>`.
- **Ready:** refuses merge commits, and a fold that would empty the workline, before moving or
  pushing it. The dry run tags subjects as `--apply` does, and `--apply` stops when the
  workline moved since it was inspected.
- **While something is in progress:** a mutating command refuses during a rebase. An interrupt
  aborts the rebase or trial worktree `wl` started and exits 130. A rejected push no longer
  prints git's `git pull` advice.
- **Tests:** fault injection covers every state-changing git step of `rebase`, `ready`,
  `ready --individual`, `close`, `up`, `sign`, `reset` and `graft`. Concurrency tests race real
  clones over one remote.

## 0.1.1 - 202612.26

End of early-days legacy: `wl` stands on its own as a layer over `git` and `gh`, works from
forks, and brings its status, checks, exit codes and docs up to date.

- **Forks (`--upstream` / `UPSTREAM=1`):** work from a fork on its parent repository — `up`
  syncs the fork's `main`, `pr` and `ready` propose and mark ready there without requiring
  signatures, and `gh` targets `origin` whatever its default repository.
- **Graft and landing:** `graft` opens the workline at the pull request's merge-base and
  fast-forwards to its head; `up` carries dirty changes when returning a landed workline to
  `main`; `prune` reads `git` push refusals in English regardless of locale.
- **Status and checks:** `status` adds `draft`, `approved` / `changes requested`, and `!GONE` /
  `!HEAD` on `line` (`"gone"` in JSON); `branches` marks drafts; `ready --individual` tracks
  unchecked commits as a task list in the pull request body and prints passed/skipped check
  counts at each step.
- **Exit codes:** aligned for `&&` chaining (`0` when work can go on, `1` when action or a fix
  is needed — including requested changes in `checks` — `2` for invalid invocations).
- **Distribution and tooling:** distributed from git alone; ships `hooks/commit-msg`;
  `completion` leaves itself out of candidates; `tests/run` runs tests in parallel across
  workers.
- **Docs and skill:** moved `Running with mani` off the workline path in the README and
  `wl --help`; clarified `wl`'s inception and that `git` and `gh` stay directly available
  whenever `wl` does not fit.

## 0.1.0 - 202612.24

The first release: a workline's life cycle on `git` and `gh`, from opening it to landing it on
`main` by fast-forward.

- **Work:** `branch` opens or switches to a workline; `up` fetches and fast-forwards, joins a
  shared workline and returns to `main` once it has landed; `graft` takes a pull request from a
  fork onto a new workline; `fixup`, `amend` and `squash` commit what `ready` folds; `rebase`
  replays onto `origin/<w>`, then `origin/main`; `reset`, `sign` and `treeat`.
- **Publish:** `push`, with lease when rewritten; `pr` opens or updates the draft pull request
  with its `Closes` lines; `ready` folds fixups, tags, signs, pushes and marks it ready, one
  commit at a time with `--individual`; `checks` shows its checks and review state.
- **Land:** `close` fast-forwards `main` to the workline and deletes it; `prune` and
  `branches`.
- **Inspect:** `status`, `dirty`, `files`, `ds`, `worklog`, `history`, `patch`, `news` and
  `tips`.
- **Git hook and shell:** `commit-msg` tags commit subjects with the workline; `completion`
  prints the bash completion.
- **Modes:** rewriting, landing and deleting are dry runs without `--apply`; `--no-gh` runs on
  `git` alone, `--local` off the network and `--json` prints one object; every mode has an
  environment form, which the `mani` tasks in `tasks.yaml` pass.
- **Install:** `install.sh` clones `main` or a tag, with bash completion and the agent skill;
  `wl --version` is `git describe` of the checkout.

## Inception

`wl`'s CLI reflects the taste developed over 30 years at the command line, 15 of them typing
`git` commands, developing aliases and learning the moves. At enterprise-R, `mani` runs those
moves across the org's repositories. Its YAML tasks soon became hard to maintain, so `wl` was
extracted into a standalone bash script. Later it started feeding JSON to other internal tools.
Use added features and bug fixes until it outgrew a shell file, and it became critical
infrastructure requiring strict quality standards. This is its rewrite in Python, in the open.
