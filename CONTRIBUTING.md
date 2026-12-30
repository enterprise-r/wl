# Contributing

Pull requests are welcome. `main` is a linear history of commits signed by a maintainer, each
of which passed the checks, and it moves only by fast-forward: no merge, squash or rebase
button lands here. Nobody pushes to `main` directly — not even a maintainer or `wl close`.

## The flow

A pull request from a fork lands through a [workline](README.md#worklines) on this repository,
where its checks run with the repository's secrets and a maintainer signs each commit:

```mermaid
sequenceDiagram
    participant C as Contributor
    participant P as Pull request n
    participant M as Maintainer
    participant W as Workline w
    participant A as Gatekeeper app
    participant main as main
    C->>P: open from a fork
    M->>P: review, with Test passing
    Note over M,P: once it looks good
    M->>W: wl graft n w --apply
    P-->>W: fast-forwarded, n shows merged into w
    M->>W: wl rebase --apply, wl sign --apply
    M->>W: wl ready --individual --closes <issues> --apply
    Note over W: Test and bookkeeping pass on each commit
    M->>W: approve with /ff
    A->>main: fast-forward to w
```

## Contributors

Work on a workline with `wl`, as [its skill](skills/wl/SKILL.md) says: an AI agent reads it
first. In your fork's checkout, set `UPSTREAM=1`. `wl` then works on this repository from your
fork: `wl up` brings your fork's `main` up to date, `wl branch <w>` opens the workline `<w>` on
it, and `wl push` pushes your commits.

- One change per commit: complete with its tests and docs, and making sense on its own to a
  reader of `main`.
- Subject: one line saying what changed, imperative and in sentence case, with no type prefix
  and no trailing period. A body only for a drastic change, in a few lines. Tags in brackets
  follow the [commit grammar](README.md#commit-grammar). [`hooks/commit-msg`](hooks/commit-msg)
  adds the workline's tag when `git config core.hooksPath hooks` makes it git's hook, in this
  repository or copied into any other's. Without it, `wl ready` adds the tag.
- On top of `main`, with no merge commits. Changes asked for in review go in as fixups of the
  commits they change, with `wl fixup <sha>`: `wl ready --apply` folds them, pushes to your
  fork and updates the pull request.
- Run [`tests/run`](README.md#tests) before you push: every test passes and every line of `wl/`
  runs. It is the `Test` check.

Open the pull request with `wl pr --closes <issue> --apply`: a draft on this repository, titled
`<w>`, that `wl pr --apply` updates after each push, and `wl ready --apply` marks ready for
review. It carries only the code: anything else a reviewer needs goes in the issue it closes,
opened first when there is none.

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
`wl sign --apply`, and `wl ready --individual --closes <issues> --apply` for the issues `#<n>`
closes (opened as another account with `GH_PR_USER`), so that each commit passes the checks.
Land it by approving the pull request with `/ff` (`gh pr review <n> --approve --body /ff`) —
`wl close` cannot push to `main` here ([Guarding main](#guarding-main)). Once it lands, `wl up`
returns to `main` and `wl prune` cleans up.

A maintainer's own work is a workline from the start, with no graft.

A release is a section of [CHANGELOG.md](CHANGELOG.md). A workline may add its entries under
`## [Unreleased]` as it lands. A release commit curates them into `## [X.Y.Z] - <date>`, under
a summary of the milestone, leaves `## [Unreleased]` empty and updates the comparison links.
`.github/release-notes X.Y.Z < CHANGELOG.md` prints the notes it will publish, or why it is
refused. Once it lands, release it from `main`'s tip with
`gh workflow run tag.yml -f version=X.Y.Z`: only a maintainer may. The gatekeeper app, the only
creator of `v*` tags, tags the commit and publishes the release with the section as its notes.
If publishing fails, re-run the failed run (`gh run rerun <id>`): it keeps the commit,
publishes what is missing and passes once released. A published release is immutable but for
its title and notes. Past the 30 days GitHub keeps a run for re-runs, a maintainer publishes a
tag left without a release by hand, from the same section:

```sh
git show vX.Y.Z:CHANGELOG.md | .github/release-notes X.Y.Z |
  gh release create vX.Y.Z --verify-tag --title vX.Y.Z --notes-file -
```

## Guarding main

This repository is the dojo — a place of discipline. We train every move of a workline here
with `wl`, except the last one: `wl close` is refused at the gate. Neither a maintainer, nor an
agent, nor an organization owner, nor any button on GitHub can push to `main` directly.

`wl` guards `main` from afar, on your machine: with `git config core.hooksPath hooks`,
[`hooks/pre-push`](hooks/pre-push) refuses any push to `main` but that of `wl close`, which
`WL_COMMAND` names ([Guarding main on your machine](README.md#guarding-main-on-your-machine)).
It does not tell you how to guard it on the remote. Ultimate `main` integrity needs the server
on your side, so here GitHub locks `main` and every `v*` release tag behind one gatekeeper app,
answering only to a maintainer's `/ff` approval or release dispatch from `main` itself:

```mermaid
flowchart LR
    W["Your machine<br/>wl: branch, rebase, sign, pr, ready"] -->|workline| G["GitHub<br/>checks & signatures"]
    W --x|wl close| M(["main & v* tags"])
    G -->|maintainer /ff| A["Gatekeeper app<br/>from main only"]
    A -->|fast-forward / tag| M
```

`wl` ships no app and does not dictate your remote: `.github/workflows/` is only this
repository's example, for anyone who also wants to take up github-fu.
