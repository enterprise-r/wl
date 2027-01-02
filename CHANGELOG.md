# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), with dates as
`YYYYMM.DD`. From 1.0.0 this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The [roadmap](https://github.com/enterprise-r/wl/issues/1) takes it from here.

## [Unreleased]

### Fixed

- `files` and `ds` say `no merge base` before the first commit, or when the branch shares no
  history with `origin/main` (or, in `files`, its upstream), instead of only git's `fatal:`.
- `status` says `no HEAD` before the first commit, instead of `no origin/main`.
- `push` saves the lease of a push git then fails to track, so a rewrite can still be pushed,
  and `push` and `ready` then say `<b> pushed, not tracked`.
- `ready` folds onto the `origin/main` it checked, even when another fetch moves it meanwhile.
- `checks --wait` and `ready --individual` say `<w> has no open pull request` when it closes as
  they wait, instead of `gh failed`.
- `push`, `pr`, `ready`, `sign`, `close` and `checks` stop when git fails to list or compare
  commits, instead of taking them as signed, folded, tagged or unchanged since review.
- Every command stops with exit 1 and git's error when git fails to answer, instead of taking
  it as a no, which could skip a push, keep a branch or hide uncommitted changes and exit 0.
- `push`, `ready`, `close` and `prune` say what they did when git fails after a push.
- `branch` says `fetch failed` when `origin` has the workline but git cannot fetch it, instead
  of opening a new one of that name.
- Fetches update and prune `origin/*` atomically, so a ref conflict leaves none half moved.
- Every push to `origin` checks a lease at the ref it fetched, so `push` is refused when a
  colleague opened the branch at another commit in between, instead of recording it as its own
  to delete on `undo`, and `close` and `graft` stop when `origin/main` or the opened workline
  moved in between.
- `close` and `up` advance or create `main` and a joined workline only when git can
  fast-forward or create them exclusively, keeping commits added there after `wl` read the
  branch.
- Lease and undo refs under `refs/wl/` are updated and deleted in `git update-ref --stdin`
  transactions against the refs `wl` read, and `undo` resets the branch before touching them.

## [0.2.4] - 202701.02

An extra release in the `0.2` series, for one feature and the fixes of a young tool: git's
hooks can now guard `main` on your machine, leaving landing to a human while agents do the
rest, and `ready` signs what it proposes. Architecture and hardening come next, on the way to
`0.3`.

### Added

- `WL_COMMAND` names the `wl` command to git's hooks, so `hooks/pre-push` can refuse any push
  to `main` but that of `wl close`, and an agent harness keep landing for a human.

### Changed

- `ready` signs unsigned commits, fixups included, as it folds and tags, instead of refusing
  them: it lists each other one as `sign <sha> <subject>`, and says `<w> signed` once signed.
- `ready`, and `close` refusing what it would still do, list a commit to fold as
  `fold <sha> <subject>`.
- The dry run of `ready` lists the commits a push would replace on `origin` when it folds, tags
  or signs too.
- `push` refuses unsigned commits `origin/<w>` lacks, but from a fork with `--upstream`, which
  it now takes.

### Fixed

- `ready` keeps the body lines starting with `#` of a commit it tags, rewords or squashes.
- `ready --individual` writes unchecked commits as `[ ]` tasks when opening a pull request,
  instead of plain bullets until the first commit's checks finish.

## [0.2.3] - 202612.30

The `0.2` point releases have established the core features and CLI interface for daily
operations and power users, on Linux and macOS: `wl ready` takes a workline straight from local
commits and fixups to an open pull request, `pr` stays for drafts, and per-run options live
strictly on the command line. From here the series rounds off what daily use brings up, and
levels up the architecture and hardening on the way to `0.3`.

### Added

- Official macOS support, with the full test suite verified on macOS (run on demand in CI).
- `WORKLINE.md` defines the workline model: how issues, branches, commits and repositories
  relate.

### Changed

- `ready` publishes the folded history wherever it differs from `origin/<w>` — including a
  workline never pushed, so no fixup ever reaches `origin` — and opens the pull request ready
  for review when none is open, taking `--closes` as `pr` does. `--no-gh` pushes as well;
  `--local` folds locally only. Its dry run lists the commits a push would replace on `origin`,
  and it ends with what it did (`<w> ready`, `<w> opened for review`, `<w> pushed` or
  `<w> folded`).
- `ready --individual` takes a draft out of draft (or opens the pull request ready for review)
  before stepping, never returning it to draft, so checks that skip drafts run on every commit.
- `pr` opens and updates drafts only: `DRAFT=0` is gone, as `ready` opens pull requests for
  review.
- Per-run options are read from the command line only: `ONTO`, `MERGE`, `WAIT`, `ALL`, `DRAFT`
  and `REMOTE` remain `mani` task variables in `tasks.yaml`, mapped to `--onto`, `--no-merge`,
  `--wait`, `--replace-closes`, `--draft` and `--remote`. `checks` waits only with `--wait`.

### Fixed

- `pr` tells a branch never pushed from one ahead of `origin/<w>` or rewritten since its push.
- `prune`, `up` and `close` count a branch as landed when every commit over `origin/main` makes
  the same change as one there, whitespace included, even after `main` has changed the same
  lines.
- `ready --individual` counts a commit as checked only when its `Test` check succeeded, not
  when checks were only skipped.

## [0.2.2] - 202612.29

For early adopters: fewer tokens in what `wl` says, and `wl env` to attach to an issue.

### Added

- `wl env` prints the versions of `wl`, `python`, `git` and `gh`, and the modes set in the
  environment, touching no repository or network; `--env` prints the modes alone. Its `mani`
  task shows them for each checkout, with the modes `mani.yaml` sets for each project.

### Changed

- A push says GitHub's banner offering a pull request for a new branch as `!PR`, passing on
  what else `origin` says; `status` says `pr !PR` on a workline with none.

### Fixed

- Release tags show their commit's signature as Verified.

## [0.2.1] - 202612.27

Open beta: anyone may install and use `wl`, and take its updates safely. Used on Linux only so
far; after a local rewrite, `pr` and `ready` still report the branch as unpushed rather than
diverged.

- `close --review` lands only a pull request a maintainer approved at a commit that changes
  `main` as its tip does.
- `undo` previews and puts back the last command that moved a workline or `main`.
- `-C <path>` runs `wl` as if started in `<path>`.
- `wl --help` and the installer end with the line that updates `wl`.
- Updates arrive reviewed: this repository's `main` moves only when a maintainer approves a
  pull request.

## [0.2.0] - 202612.26

Battle tested. Commands act on what they inspected, and a fault leaves work intact with a way
forward. Needs git 2.45 or newer and gh 2.49 or newer.

- A rewrite or a landing keeps a branch that has moved since it was inspected.
- Fault-injection and concurrency tests cover rewriting and landing.

## [0.1.1] - 202612.26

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

## [0.1.0] - 202612.24

The first release: a workline's life cycle on `git` and `gh`, from opening it to landing it on
`main` by fast-forward.

`wl`'s CLI reflects the taste developed over 30 years at the command line, 15 of them typing
`git` commands, developing aliases and learning the moves. At enterprise-R, `mani` runs those
moves across the org's repositories. Its YAML tasks soon became hard to maintain, so `wl` was
extracted into a standalone bash script. Later it started feeding JSON to other internal tools.
Use added features and bug fixes until it outgrew a shell file, and it became critical
infrastructure requiring strict quality standards. This is its rewrite in Python, in the open.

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

[unreleased]: https://github.com/enterprise-r/wl/compare/v0.2.4...HEAD
[0.2.4]: https://github.com/enterprise-r/wl/compare/v0.2.3...v0.2.4
[0.2.3]: https://github.com/enterprise-r/wl/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/enterprise-r/wl/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/enterprise-r/wl/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/enterprise-r/wl/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/enterprise-r/wl/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/enterprise-r/wl/releases/tag/v0.1.0
