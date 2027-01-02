---
name: wl
description: >-
  Run a workline on short-lived branches through git and GitHub with wl. Use when opening,
  joining, updating, rebasing, signing, undoing, proposing, checking, landing, closing or
  pruning a workline, or when wl reports diverged, conflicts, never up, moved on origin or
  unsigned.
---

# wl

A workline is the unit of work: one name `<w>`, for its branch in every repository it touches
and for the tag on its commits. Issues say why and commits say what, many to many, and one
commit is enough ([WORKLINE.md](../../WORKLINE.md)). `main` is the only long-lived branch; a
workline's is short-lived, rebased, never merged, and lands by fast-forwarding `main`. Its
leader opens it and rewrites its history; followers commit to it and take the rewrites.

`wl` adds to `git` and `gh`, without replacing them: a workline is an ordinary branch and pull
request. Use `git` or `gh` directly whenever `wl` does not fit — staging and committing,
inspecting history or diffs, cherry-picking, hand-editing commits, non-workline branches, or
other GitHub work — and let `wl` pick up from there.

`wl --help` lists the commands and `wl <command> --help` the options of one.

## Rules

- Run `wl status` first: branch, uncommitted files, ahead and behind its upstream (`line`) and
  `origin/main` (`main`), and pull request. The `pr` line adds `draft`, and `approved` or
  `changes requested`, when the pull request is a draft or has that review, and is `!PR` with
  none. `line !PUSH` means it was never pushed; `!GONE` means its upstream was deleted; `!HEAD`
  means detached.
- `graft`, `rebase`, `sign`, `undo`, `pr`, `ready`, `close`, `prune`, `reset`, a forced `push`
  and an `up` that resets need `--apply`. Without it they print what they would do, marked
  `(dry-run)`: show that, and apply once it is approved.
- These act at once: `branch` switches; `push` and `up` fast-forward; `close` deletes a
  workline that has landed.
- Never land or discard a workline without explicit approval, whether with `wl`, `git` or `gh`.
  `wl close --apply` lands it on `main`; `--no-merge --apply` discards it with its commits.
- `wl reset --apply` discards uncommitted and untracked files: look at them first.
- `wl up --apply` resets a diverged workline to `origin/<w>`, dropping the commits its dry run
  lists as `local`: keep them with `wl rebase` instead, unless they are to go.
- Run `wl up` before any rewrite, with `wl` or `git`. It saves what is on `origin` as the lease
  a forced push checks, so nobody's commits are overwritten. Push the rewrite with
  `wl push --apply`. Force-push with `git` only as `wl push` names it, where it refuses to drop
  `origin` commits, and only once a member approves dropping them.
- Apply `rebase` with `--local --apply`: it skips the fetch, so it does what the list showed.
- `wl undo` lists what the last `wl` command to move `<w>` or `origin/<w>` moved, and `--apply`
  puts it back, the lease too; run again, it redoes. It leaves the pull request as it is. When
  the tip moves back, commits made since with `git` go `out` with the rest, and the redo brings
  them back. On `main`, it puts back the tip an `up` moved, until the next `up`. An update of
  `wl`'s own checkout that breaks `wl` is put back with `git` instead:
  `git reset --keep main@{1}` there.

## Steps

1. Open: `wl branch <w>`, from `origin/main` when new. Join another's: `wl up <w>`, from a
   clean `main`.
2. Commit, then `wl push`. It refuses unsigned commits `origin/<w>` lacks: `wl sign --apply`
   first, or leave them local for `wl ready` to sign. Take others' commits with `wl up`.
3. Fix a commit already made with `wl fixup <sha>` or `wl squash <sha>`, or reword it with
   `wl amend <sha>`; `ready` folds them. With no `<sha>` they take the only commit, else list
   the targets as `<sha>  # <subject>` and exit 1. `amend` and `squash` open the editor: set
   `GIT_EDITOR` to a command that writes the message.
4. Replay onto `origin/<w>`, then `origin/main`: `wl up`, `wl rebase`,
   `wl rebase --local --apply`, `wl push --apply`. A follower stops at `origin/<w>`:
   `--onto branch`.
5. Propose: `wl pr --closes 12,13`, then with `--apply`. It opens or updates a draft whose body
   lists the commits. The workline must be on `origin/main`, signed and pushed.
6. Mark ready: `wl ready`, then `wl ready --apply`. It folds the fixups, tags the subjects,
   signs the unsigned commits, pushes with lease, even a workline never pushed, and takes the
   pull request out of draft. With none open, it opens it ready for review, with `--closes` as
   `pr` takes it. Skipping step 5, it proposes with no fixup ever pushed. Its dry run lists
   `fold <sha>` for each commit to fold, `tag <sha>` for each subject to tag, `sign <sha>` for
   each other unsigned commit, the `origin` and `local` commits of a push that replaces others,
   `<w> signed (dry-run)` when it would sign, `<w> pushed (dry-run)` when it would push and,
   with `--individual`, `step <subject>` for each commit the pull request stops at. It ends
   with `<w> ready` once the pull request is marked ready, `<w> opened for review` once opened,
   `<w> pushed` with `--no-gh`, or `<w> folded` with `--local`.
7. Follow: `wl checks`, or `wl checks --wait`. It exits 1 when a check failed or changes are
   requested.
8. Land, once approved: `wl close --apply`. It needs the pull request at the workline's tip,
   not a draft, with no changes requested and its checks passed. `--review` (`REVIEW=1`) also
   needs it approved by a maintainer, with Maintain or Admin, at a commit that changes `main`
   as the tip does: a rebase keeps the approval.
9. Elsewhere, `wl up` returns a landed workline to `main`, and `wl prune` lists the branches
   left over.

To look: `wl worklog` (commits), `wl ds` (diff stat), `wl files` and `wl patch` (the whole
diff, uncommitted changes included), all over `origin/main`; `wl dirty` (uncommitted files),
`wl branches` (live branches and their pull requests, a draft marked `draft`), `wl news`
(`main` since midnight) and `wl env` (tool versions and set modes, `--env` the modes alone).

To land another's pull request, as one from a fork: `wl graft <n> <w>` names the head commit it
would merge; once that is the one reviewed, `--apply` opens `<w>` with its commits merged in,
where they branched from `main`; then `wl rebase --apply` (when it says
`<w> not on origin/main`) and `wl ready --apply`, which signs them, with `--closes` for
`#<n>`'s issues (or `wl sign --apply`, `wl push --apply` and step 5 for a draft).

To work from a fork, pass `--upstream` or set `UPSTREAM=1` in that checkout: `wl` runs `gh` on
the fork's parent, `wl up` syncs the fork's `main` from it first, `wl pr --apply` and
`wl ready --apply` propose and mark your pull request ready there, they and `wl push` needing
no signature, and `status`, `checks`, `branches` and `prune` see your pull requests there.
`graft`, `close` and `ready --individual` refuse it: they act as maintainer of the repository
`gh` runs on.

## Commit subjects

A subject ends with the workline's tag, any issues of its repository inside: `Say b [<w> #12]`.
[`hooks/commit-msg`](../../hooks/commit-msg) runs `wl commit-msg` as git's hook:
`git config core.hooksPath hooks` in `wl`'s checkout, or a copy in any other's hooks. Without
it, `wl ready` adds the tag. `[fix]` and `[bonus]` mark an unrelated fix or improvement of one
commit, and are kept. A `Mechanical` trailer marks a commit that makes no substantive change.

## Outputs

`-` means nothing to do: on `main`, or already done. On another branch than the one asked for,
nothing is printed, nor by `patch` with no diff; `up <w>` says which branch blocks the join.
Exit codes let commands chain with `&&`: `0` when work can go on (done, nothing to do, out of
`BRANCH=<w>` scope, a branch kept by policy, or a clean dry-run preview ready for `--apply`),
`1` when something failed or requires you (error, refusal, conflict, failed check or requested
changes, partial cleanup failure, or a `push` or `up` that cannot proceed without `--apply`),
and `2` for a command line or mode `wl` cannot run, said on stderr. A failing command says why,
with git's error where git refused.

| Output                                                                | Next                                                                                           |
| --------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| `<b> pushed (dry-run)`                                                | `push`: review the `origin` lines, then `wl push --apply`; `ready`: `wl ready --apply`         |
| `!PR`                                                                 | the push opened the workline on GitHub, with no pull request: `wl pr` or `wl ready`            |
| `<b> folded`                                                          | folded in this checkout only: `wl ready --apply` pushes it                                     |
| `#N open with no origin/<b>, fetch it`                                | this clone does not track `<b>`: `git fetch origin <b>:refs/remotes/origin/<b>`                |
| `<b> not on origin/main, rebase it`                                   | `wl up`, `wl rebase --local --apply`, then `wl push --apply`                                   |
| `<b> diverged, rebase onto origin/<b> keeps both`                     | keep both with `wl rebase` (`--onto branch` as follower), or drop `local` with `wl up --apply` |
| `<b> conflicts, rebase by hand`                                       | step aborted; redo it with `git` (below), resolve, then run the `wl` step again                |
| `<b> not rebased`                                                     | aborted; git's error says why                                                                  |
| `<b> has merge commits, rebase it`                                    | `git rebase origin/main`, then `wl push --apply`                                               |
| `rebase in progress, finish or abort it`                              | `git rebase --continue` or `git rebase --abort`, then the `wl` step again                      |
| `<b> changed locally, run ready again`                                | `<b>` moved in this checkout while `wl` ran: look at it, then run it again                     |
| `<b> moved locally, kept`                                             | `<b>` gained commits while `wl` deleted it: look at them before deleting `<b>`                 |
| `<b> shares no history with origin/<b>`                               | unrelated histories: reconcile them with `git` before pushing                                  |
| `<b> not a workline name`                                             | rename it lowercase, with no `/`: `git branch -m <w>`                                          |
| `<b> never up, rebase it or git push ...` / `<b> moved on origin ...` | review the `origin` commits listed, then `wl rebase`; to drop them, the `git push` it names    |
| `<b> unsigned, sign it`                                               | `wl sign --apply`, then `wl push --apply`                                                      |
| `origin/main behind <o/r>'s main, up it`                              | `wl up`, then `wl rebase --local --apply` and `wl push --apply`                                |
| `origin not a fork, drop UPSTREAM=1`                                  | unset `UPSTREAM=1` in this checkout                                                            |
| `<cmd> is for a maintainer, drop UPSTREAM=1`                          | unset it; `graft`, `close` and `ready --individual` are a maintainer's                         |
| `up needs gh to sync the fork, drop GH=0`                             | `wl up` with `gh`                                                                              |
| `ready --individual needs gh, drop GH=0`                              | `wl ready` with `gh`                                                                           |
| `ready --closes needs gh, drop GH=0`                                  | `wl ready` with `gh`, or without `--closes`                                                    |
| `<b> not pushed, push it` / `<b> ahead of origin/<b>, push it`        | `wl push`                                                                                      |
| `<b> differs from origin/<b>, push it`                                | `wl push` lists the rewrite, `wl push --apply` pushes it                                       |
| `<b> blocked`, `dirty`, `main dirty`                                  | git's error says what: commit, move a colliding file, or `wl reset --apply`                    |
| `main has local commits, switch to main to resolve`                   | keep them with `git branch <w2> main`, `git branch -f main origin/main`, then `wl close` again |
| `reset failed`                                                        | git's error says which path it could not discard: fix it, then run it again                    |
| `<b> empty after fold, close --no-merge to discard`                   | fixups cancel every commit: adjust them, or discard it with `wl close --no-merge`              |
| `<b> not deleted`                                                     | git's error says why, as when another worktree has `<b>`: free it, then `wl prune`             |
| `origin/<b> not deleted: ...`                                         | origin refused, or `origin/<b>` moved since the fetch: look at it, then run it again           |
| `no origin/main`                                                      | fetch, or check that `origin` has `main`                                                       |
| `no HEAD`                                                             | nothing is committed here yet: make the first commit                                           |
| `no merge base`                                                       | make the first commit, or reconcile unrelated history (`origin/main` or upstream) with `git`   |
| `<w> exists`                                                          | `graft` opens a new workline: pick another name                                                |
| `#N not open` / `#N is a draft` / `#N not based on main`              | nothing to graft yet: ask its author                                                           |
| `#N moved since gh read it`                                           | review its new head, then `wl graft` again                                                     |
| `#N shares no history with main`                                      | not grafted: ask its author to branch from `main`                                              |
| `#N not retargeted, <w> left on origin` / `#N not merged, ...`        | gh's or git's error says why: fix it and finish by hand, or delete `<w>` on `origin`           |
| `#N not at <h>, left retargeted onto <w>`                             | `#N` moved or gh failed: `<w>` holds `<h>`; review the new head, or delete `<w>` on `origin`   |
| `<b> checked out, switch to main to join <w>`                         | find out why `<b>` is checked out; with its work committed, `wl branch main` and `wl up <w>`   |
| `origin/<b> moved since <cmd>`                                        | someone pushed after `<cmd>`: `undo` leaves it; `wl up`, then fix forward                      |
| `lease of <b> not put back`                                           | `undo` put back what it had moved: git's error says why, then run it again                     |
| `<b> undo not saved`                                                  | done, but `undo` cannot undo it: git's error says why                                          |
| `<b> pushed, lease not saved`                                         | pushed, but the next rewrite is refused as `never up`: `wl push` again saves the lease         |
| `<b> pushed, not tracked`                                             | pushed; git's error says why it has no upstream: `git branch -u origin/<b>`, then run it again |
| `no origin URL`                                                       | `git remote add origin <url>`: `wl` finds the repository on GitHub by it                       |
| `push failed`                                                         | origin or a hook refused: git's error says why, then run it again                              |
| `fetch failed`                                                        | origin not reached or a ref refused: git's error says why, then run it again                   |
| `worktree failed`                                                     | git or a hook refused the fold its worktree: fix it, then run `wl ready` again                 |
| `<b> unmerged`                                                        | not landed; finish it or switch to `main`                                                      |
| `kept <b> (unmerged)`                                                 | its upstream is gone with commits not landed; ask before deleting it                           |
| `discarded <h> <subject>`                                             | `close --no-merge` drops this commit: check it before `--apply`                                |
| `#N is a draft, ready it`                                             | `wl ready --apply`                                                                             |
| `#N checks running: ...` / `#N no checks yet`                         | `wl checks --wait`                                                                             |
| `#N no checks, its workflows have not run`                            | find out why CI has not run on the tip                                                         |
| `#N checks failed: ...`                                               | fix the failing checks                                                                         |
| `<b> stopped at <h>, checks failed: ...` / `..., no checks, ...`      | fix `<h>` with a fixup, or why CI has not run, then `wl ready --individual --apply` again      |
| `#N head not at <h>`                                                  | GitHub has not taken the push yet: run `wl ready --individual --apply` again                   |
| `#N still a draft`                                                    | `gh` could not take it out of draft: run `wl ready --apply` again                              |
| `changed since review` / `#N changed since review`                    | code changed since the last review; review again                                               |
| `#N not approved by a maintainer, review it`                          | `close --review`: a maintainer approves the pull request at its tip                            |

A step that conflicts is redone with `git`:

- `rebase` onto `origin/<w>`: `git rebase --onto origin/<w> <base>`, `<base>` the parent of the
  oldest `local` commit its dry run lists. A commit rewritten since the lease conflicts there
  with its old version, or is dropped for it when only reworded.
- `rebase` onto `origin/main`: `git rebase origin/main`.
- `ready`, which prints `fold <step> <sha>` first:
  `GIT_SEQUENCE_EDITOR=true git rebase -i --autosquash origin/main`.

## Modes

- `--no-gh` runs without GitHub, as when it fails or costs too much: no `gh` call, `git` and
  `origin` as usual, the local branch in place of its pull request.
- `--local` runs without the network: no fetch, push or `gh` call.
- `--json` prints one JSON object on a single line, `null` for `-`.
- `--upstream` works from a fork on its parent (`UPSTREAM=1`). Commands that take no
  `--upstream` ignore `UPSTREAM=1`, except `graft` and `close`, which refuse it.
- Modes (`APPLY=1`, `GH=0`, `LOCAL=1`, `JSON=1`, `UPSTREAM=1`, `BRANCH=<w>`) and standing
  settings (`REVIEW=1`, `INDIVIDUAL=1`, `GH_PR_USER`) may come from the environment; per-run
  choices are flags only. A command that takes no `--local` or `--json` refuses `LOCAL=1` or
  `JSON=1` too, except `env`, which shows them and refuses none. `BRANCH=<w>` acts only where
  `<w>` is checked out.
- `BIN=1` is for repositories of generated files. It discards uncommitted and untracked files
  before a step: always for `branch`, `treeat`, `close`, and `up` when it switches; for
  `rebase`, `sign`, `undo`, `graft` and an `up` that resets, with `--apply`.
