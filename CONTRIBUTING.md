# Contributing

Pull requests are welcome. `main` is a linear history of commits signed by a maintainer, each
of which passed the checks, and it moves only by fast-forward: no merge, squash or rebase
button lands here. GitHub enforces the history, the signatures and the checks of the commit
that lands when an approving review whose body is `/ff` fast-forwards `main`; `wl close` holds
itself to the checks. A maintainer sees to the rest in review.

## The flow

A pull request from a fork lands through a [workline](README.md#worklines) on this repository,
where its checks run with the repository's secrets and a maintainer signs each commit:

```mermaid
sequenceDiagram
    participant C as Contributor
    participant P as Pull request n
    participant M as Maintainer
    participant W as Workline w
    participant main as main
    C->>P: open from a fork
    M->>P: review, with Test passing
    Note over M,P: once it looks good
    M->>W: wl graft n w --apply
    P-->>W: fast-forwarded, n shows merged into w
    M->>W: wl rebase --apply, wl sign --apply, wl push --apply
    M->>W: wl pr --apply, wl ready --individual --apply
    Note over W: Test and bookkeeping pass on each commit
    M->>main: fast-forward to w
```

## Contributors

Work on a workline with `wl`, as [its skill](skills/wl/SKILL.md) says: an AI agent reads it
first. In this fork's checkout, set `UPSTREAM=1`. `wl` then works on this repository from your
fork: `wl up` brings your fork's `main` up to date, `wl branch <w>` opens the workline `<w>` on
it, and `wl push` pushes your commits.

- One change per commit: complete with its tests and docs, and making sense on its own to a
  reader of `main`.
- Subject: one line saying what changed, imperative and in sentence case, with no type prefix
  and no trailing period. A body only for a drastic change, in a few lines. Tags in brackets
  follow the [commit grammar](README.md#commit-grammar). [`hooks/commit-msg`](hooks/commit-msg)
  adds the workline's tag when `git config core.hooksPath hooks` makes it git's hook, in this
  repository or copied into any other's. Without it, `wl ready` adds the tag once the workline
  is grafted.
- On top of `main`, with no merge commits. Changes asked for in review go in as fixups of the
  commits they change, with `wl fixup <sha>`: `wl ready` folds them once grafted.
- Run [`tests/run`](README.md#tests) before you push: every test passes and every line of `wl/`
  runs. It is the `Test` check.

Open the pull request with `wl pr --closes <issue> --apply`: a draft on this repository, titled
`<w>`, that `wl pr --apply` updates after each push. Mark it ready for review with
`gh pr ready <n> --repo enterprise-r/wl` once it is. It carries only the code: anything else a
reviewer needs goes in the issue it closes, opened first when there is none.

`bookkeeping / bookkeeping` checks formatting with Prettier, shfmt, Ruff and Biome, configured
in [`enterprise-r/.github`](https://github.com/enterprise-r/.github/tree/main/formatters).

You stay the author of your commits. Your pull request shows as merged into the workline, and
the workline's pull request lands them.

## Maintainers

Review the pull request. Once it looks good, graft it onto a new workline `<w>`:
`wl graft <n> <w>` names the head commit it would merge: check it is the one you reviewed, then
run it with `--apply`. It opens `<w>` where `#<n>` branched from `main`, retargets `#<n>` onto
it and fast-forwards `<w>` to the head it names.

Then, as for any workline: `wl rebase --apply` when `graft` says `<w> not on origin/main`,
`wl sign --apply`, `wl push --apply`, `wl pr --apply` with the issues `#<n>` closes, and
`wl ready --individual --apply`, so that each commit passes the checks. Land with an approving
`/ff` review or `wl close --apply`.

A maintainer's own work is a workline from the start, with no graft.
