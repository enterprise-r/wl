# Contributing

Pull requests are welcome. `main` is a linear history of signed commits, each of which passed
the checks, and it moves only by fast-forward: no merge, squash or rebase button lands here.
GitHub enforces the history, the signatures and the checks of the commit that lands. A
maintainer sees to the rest in review.

## Commits

- One change per commit: complete with its tests and docs, and making sense on its own to a
  reader of `main`.
- Subject: one line saying what changed, imperative and in sentence case, with no type prefix
  and no trailing period. A body only for a drastic change, in a few lines. Tags in brackets
  follow the [commit grammar](README.md#commit-grammar).
- Signed, with a GPG or SSH key on your GitHub account, so that GitHub shows each commit as
  Verified.
- On top of `main`, with no merge commits. Fold fixups before review.

## Checks

Each pull request runs two checks, and each commit must pass them, not only the last:

- `Test` runs [`tests/run`](README.md#tests): every test passes and every line of `wl/` runs.
- `bookkeeping / bookkeeping` checks formatting with Prettier, shfmt and Ruff, configured in
  [`enterprise-r/.github`](https://github.com/enterprise-r/.github/tree/main/formatters).

`wl` does it for you: `wl ready --individual` folds fixups, signs, and moves the pull request
through each commit until all of them pass.

## Review and landing

A maintainer reviews the pull request, approves it and lands it by fast-forwarding `main` to
its last commit, which passed the checks. Changes asked for in review go in as fixups of the
commits they change, folded again before landing.
