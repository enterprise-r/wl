---
name: wl
description: >-
  Run a workline, a short-lived topic branch, through git and GitHub with wl. Use when opening,
  joining, updating, rebasing, signing, proposing, checking, landing, closing or pruning a
  workline, or when wl reports diverged, conflicts, never up, moved on origin or unsigned.
---

# wl

`main` is the only long-lived branch. A workline is a short-lived branch `<w>` for one line of
work. It is rebased, never merged, and lands by fast-forwarding `main`. Its leader opens it and
rewrites its history; followers commit to it and take the rewrites.

`wl --help` lists the commands and `wl <command> --help` the options of one, with the
environment form of each.

## Rules

- Run `wl status` first: branch, uncommitted files, ahead and behind its upstream (`line`) and
  `origin/main` (`main`), and pull request.
- `rebase`, `sign`, `pr`, `ready`, `close`, `prune`, `reset` and a forced `push` need
  `--apply`. Without it they print what they would do, marked `(dry-run)`: show that, and apply
  once it is approved.
- These act at once: `branch` switches; `push` and `up` fast-forward; `close` deletes a
  workline that has landed.
- Never run `wl close` without explicit approval. `--apply` lands the workline on `main`;
  `--no-merge --apply` discards it with its commits.
- `wl reset --apply` discards uncommitted and untracked files: look at them first.
- Run `wl up` before a rewrite. It saves what is on `origin` as the lease a forced push checks,
  so nobody's commits are overwritten. Never force-push with `git`.
- Apply `rebase` with `--local --apply`: it skips the fetch, so it does what the list showed.

## Steps

1. Open: `wl branch <w>`, from `origin/main` when new. Join another's: `wl up <w>`, from a
   clean `main`.
2. Commit, then `wl push`. Take others' commits with `wl up`.
3. Fix a commit already made with `wl fixup <sha>`, or reword it with `wl amend <sha>`; `ready`
   folds them.
4. Replay onto `origin/<w>`, then `origin/main`: `wl up`, `wl rebase`,
   `wl rebase --local --apply`, `wl push --apply`. A follower stops at `origin/<w>`:
   `--onto branch`.
5. Propose: `wl pr --closes 12,13`, then with `--apply`. It opens or updates a draft whose body
   lists the commits. The workline must be pushed, on `origin/main` and signed.
6. Mark ready: `wl ready`, then `wl ready --apply`. It folds the fixups, tags the subjects,
   signs, pushes and takes the pull request out of draft.
7. Follow: `wl checks`, or `wl checks --wait`. It exits 1 when a check failed.
8. Land, once approved: `wl close --apply`. It needs the pull request at the workline's tip,
   not a draft, with no changes requested and its checks passed.
9. Elsewhere, `wl up` returns a landed workline to `main`, and `wl prune` lists the branches
   left over.

To look: `wl worklog` (commits), `wl ds` (diff stat) and `wl patch` (the whole diff,
uncommitted changes included), all over `origin/main`.

## Commit subjects

A subject ends with the workline's tag, any issues of its repository inside: `Say b [<w> #12]`.
`wl ready` adds a missing tag, as does `wl commit-msg` where it is the git hook. `[fix]` and
`[bonus]` mark a commit that stands alone, and are kept. A `Mechanical` trailer marks a commit
that makes no substantive change.

## Outputs

`-` means nothing to do: on `main`, or already done. On another branch than the one asked for,
nothing is printed, nor by `patch` with no diff. A command that fails exits non-zero and says
why, with git's error where git refused.

| Output                                                                    | Next                                                                                           |
| ------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| `<b> pushed (dry-run)`                                                    | rewritten: review the `origin` lines, then `wl push --apply`                                   |
| `<b> behind origin/main, rebase it` / `<b> not on origin/main, rebase it` | `wl up`, `wl rebase --local --apply`, then `wl push --apply`                                   |
| `<b> diverged, rebase onto origin/<b> keeps both`                         | keep both with `wl rebase --apply` (`--onto branch` as follower), or drop with `wl up --apply` |
| `<b> conflicts, rebase by hand`                                           | conflicting step aborted; rebase with `git`, resolve, then `wl push --apply`                   |
| `<b> not rebased`                                                         | aborted; git's error says why                                                                  |
| `<b> not a workline name`                                                 | rename it lowercase, with no `/`: `git branch -m <w>`                                          |
| `<b> never up, rebase it` / `<b> moved on origin since up, rebase it`     | `wl rebase --apply` (`--onto branch` as follower), then `wl push --apply`                      |
| `<b> unsigned, sign it`                                                   | `wl sign --apply`, then `wl push --apply`                                                      |
| `<b> ahead of origin/<b>, push it` / `<b> not pushed, push it`            | `wl push`                                                                                      |
| `<b> blocked`, `dirty`, `main dirty`                                      | commit or `wl reset --apply`                                                                   |
| `fetch failed`                                                            | origin not reached or a ref refused: git's error says why, then run it again                   |
| `worktree failed`                                                         | git or a hook refused the fold its worktree: fix it, then run `wl ready` again                 |
| `<b> unmerged`                                                            | not landed; finish it or switch to `main`                                                      |
| `kept <b> (unmerged)`                                                     | its upstream is gone with commits not landed; ask before deleting it                           |
| `#N is a draft, ready it`                                                 | `wl ready --apply`                                                                             |
| `#N checks running: ...` / `#N no checks yet`                             | `wl checks --wait`                                                                             |
| `#N no checks, its workflows have not run`                                | find out why CI has not run on the tip                                                         |
| `#N checks failed: ...`                                                   | fix the failing checks                                                                         |
| `<b> stopped at <h>, checks failed: ...` / `..., no checks, ...`          | fix `<h>` with a fixup, or why CI has not run, then `wl ready --individual --apply` again      |
| `#N head not at <h>`                                                      | GitHub has not taken the push yet: run `wl ready --individual --apply` again                   |
| `#N still a draft`                                                        | `gh` could not take it out of draft: run `wl ready --apply` again                              |
| `changed since review`                                                    | code changed since the last review; review again                                               |

## Modes

- `--no-gh` works on `git` alone; `--local` also skips fetch and push.
- `--json` prints one JSON object on a single line, `null` for `-`.
- Options have environment forms, to run a step over many repositories: `APPLY=1`, `GH=0`,
  `LOCAL=1`, `JSON=1`. A command that takes no `--local` or `--json` refuses `LOCAL=1` or
  `JSON=1` too. `BRANCH=<w>` acts only where `<w>` is checked out.
- `BIN=1` is for repositories of generated files. It discards uncommitted and untracked files
  before a step, for `branch`, `up` and `close` even without `--apply`.
