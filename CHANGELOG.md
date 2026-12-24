# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). From 1.0.0
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html); until then,
each version is a step of the [roadmap](https://github.com/enterprise-r/wl/issues/1).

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
