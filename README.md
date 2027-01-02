<p align="center">
  <a href="https://www.enterprise-r.com/blog/wl-dojo/"><img src="images/wl-icon.png" width="96" alt="wl logo: a punch with a bright green streak, spelling the letters w and l"></a>
</p>

# wl - git-fu moves

Short-lived branches that land on `main` as clean, linear history, even when several people
share one.

`wl` is new, in open beta: supported on Linux and macOS, experimental on Windows
([#85](https://github.com/enterprise-r/wl/issues/85)). Updates are safe to take: every change
reaches this repository's `main` reviewed, signed and fast-forwarded, as
[CONTRIBUTING.md](CONTRIBUTING.md) describes. Try it, and
[tell us](https://github.com/enterprise-r/wl/issues) how it goes.

The [wl dojo](https://www.enterprise-r.com/blog/wl-dojo/) is the way in: nine katas, from a
first workline to a shared one landed with every commit green, recorded for real on GitHub.
Agents have their own: wl comes with an [agent skill](skills/wl/SKILL.md) that runs a workline
and reads each output for its next step, and the [installer](#install) can add it. An agent
harness can let them branch, push and propose on their own and keep landing for a human, even
where `origin` guards nothing: [Guarding main on your machine](#guarding-main-on-your-machine).

`wl` adds to `git` and `gh`, without replacing them or forcing you to think in different terms.
Take it up one move at a time, starting with those that make the most sense to you, and mix it
in your normal commands.

Rebasing a shared branch by hand is where work gets lost: a force-push over a colleague's
commit, a fixup left behind, a branch gone stale. `wl` makes it a few steps on `git` and `gh`,
and lists what a rewrite or a landing would do before doing it.

Your branch, while `main` moved:

```mermaid
flowchart LR
    A(["Start the app"]) --> B(["Document the API"])
    A --> C(["Add the login page"]) --> D(["fixup! Add the login page"])
    B -.- M["main"]
    D -.- L["login"]
```

After `wl rebase`, `wl ready` and `wl close`:

```mermaid
flowchart LR
    A(["Start the app"]) --> B(["Document the API"]) --> C(["Add the login page [login]"])
    C -.- M["main"]
```

## Install

Needs `git` 2.45 or newer, `gh` 2.49 or newer (unless running in no-gh or local mode), and
Python 3.12 or newer, standard library only; the installer also needs bash 4.4 or newer (on
macOS, `brew install bash`; on Windows, Git Bash) and `curl`. It asks what to check out
(`main`, a release tag or another branch), whether to add bash completion, and whether to add
the agent skill:

```sh
bash <(curl -fsSL https://raw.githubusercontent.com/enterprise-r/wl/main/install.sh)
```

It clones into `$XDG_DATA_HOME/wl`, by default `~/.local/share/wl`, puts a `wl` that runs it in
`~/.local/bin`, lists each file it writes or removes outside the checkout, and never edits
`~/.bashrc`. To update a branch, `wl -C ~/.local/share/wl up`, as `wl --help` shows at its end;
with `--apply`, as the installer prints it, it also resets a branch force-pushed on origin. To
change what is installed, run the installer again. To uninstall, `install.sh --uninstall` in
the checkout removes and lists what it installed, and prints the command that removes the
checkout.

By hand, clone and put its `bin` on `PATH`:

```sh
git clone https://github.com/enterprise-r/wl.git ~/.local/share/wl
export PATH=~/.local/share/wl/bin:$PATH
```

`wl --version` is `git describe` of the checkout, `v*` tags only: `v0.1.0` on that release and
`v0.1.0-<n>-g<sha>` after it.

Bash completion loads at the first `wl` tab, with bash 4.4 or newer and bash-completion 2:

```sh
mkdir -p ~/.local/share/bash-completion/completions
echo 'eval "$(wl completion bash)"' > ~/.local/share/bash-completion/completions/wl
```

The agent skill, for agents reading `~/.agents/skills` or `~/.claude/skills`:

```sh
mkdir -p ~/.agents/skills ~/.claude/skills
ln -s ~/.local/share/wl/skills/wl ~/.agents/skills/wl
ln -s ~/.local/share/wl/skills/wl ~/.claude/skills/wl
```

## Worklines

A workline is one line of work under one name, its branch in each repository and its commits'
tag ("Commit grammar"): [WORKLINE.md](WORKLINE.md) defines the model. `main` is the mainline
and the only long-lived branch, and a workline's branch (`login`, `security-review`) is
short-lived: it may be force-pushed while open and lands by fast-forwarding `main`.

Anyone can work on a workline. When several people share one, whoever pushes a rewrite first is
the **leader** for that turn; everyone else **follows** by rebasing onto the branch
(`--onto branch`) before pushing, and can lead the next turn. A **maintainer** lands the
workline on `main`.

### Life cycle

The normal path from branch to landing:

```mermaid
flowchart LR
    M(["main"]) -->|branch| W["Working<br/>commit, push, up"]
    W -->|pr| D["Draft PR<br/>commit, fixup, push"]
    D -->|ready| R["In review<br/>checks"]
    R -->|close| L(["Landed<br/>on main"])
```

Rebasing onto `main` (`wl rebase`) can happen at any point; after `ready`, further commits or
fixups just go through `wl ready` again.

### Sharing a workline

Solid arrows write to `origin`, dotted arrows take from it:

```mermaid
sequenceDiagram
    participant A as Alice
    participant W as origin/login
    participant B as Bob
    participant M as origin/main
    M-->>A: wl branch login
    A->>W: wl push
    W-->>B: wl up login
    B->>W: wl push
    W-->>A: wl up
    Note over A,M: Alice rebases onto main (leads)
    M-->>A: wl rebase --apply
    A->>W: wl push --apply
    Note over W,B: Bob follows and pushes
    W-->>B: wl rebase --onto branch --apply
    B->>W: wl push
    Note over B,M: Draft PR, fixups, ready
    B->>W: wl pr --apply, fixups, wl ready --apply
    W->>M: wl close --apply
```

### Typical sequence

1. Open or switch: `wl branch <w>` (others join from a clean `main` with `wl up <w>`).
2. Commit and push: `wl push`, after `wl sign --apply` where commits are unsigned.
3. Take others' work: `wl up` (saves `origin/<w>` as the lease for the next rewrite).
4. Replay onto `origin/<w>` and `origin/main` whenever needed: `wl rebase`, review,
   `wl rebase --local --apply`, then `wl push --apply` (to follow a rewrite without moving onto
   `main`, use `--onto branch`).
5. Open or update the draft pull request: `wl pr --apply`. Keep adding commits, fixing earlier
   ones with `wl fixup`, `wl amend` or `wl squash`, and pushing as needed.
6. Fold `fixup!`/`squash!`/`amend!` commits, add missing workline tags, sign unsigned commits,
   push with lease, and mark the pull request ready for review: `wl ready`, review,
   `wl ready --apply`. To propose ready from the start, with no fixup ever pushed, skip step 5:
   `wl ready --apply` opens the pull request ready for review.
7. Check CI and review state: `wl checks` (`--wait` to wait for checks).
8. Land by fast-forwarding `main`, closing linked issues, and deleting the branch:
   `wl close --apply`.
9. Everyone else runs `wl up` to return to `main`, and `wl prune --apply` to clean up leftover
   landed branches.

### Reviewed landing

A maintainer approves a pull request before it lands. GitHub refuses an author's approval of
their own pull request, so `GH_PR_USER` has `pr` and `ready` open it as another account, for
the maintainer to approve. `close --review` lands only a pull request a maintainer, with
Maintain or Admin on the repository, approved at a commit that changes `main` as its tip does:
a rebase keeps the approval, and any other change needs a new one. Set both per machine:

```sh
export GH_PR_USER=<account> REVIEW=1
```

### Guarding main on your machine

Where `origin` cannot protect `main`, as a private repository on GitHub Free or a self-hosted
remote, your machine can. `wl` sets `WL_COMMAND=<command>` (`close`, `push`, `ready`, ...) for
every `git` its commands run, over any the caller set, with `--apply` or `APPLY=1` alike, so
git's hooks know which command runs them. [`hooks/pre-push`](hooks/pre-push) refuses any push
to `main` but that of `wl close`, in this repository or copied into any other's hooks: `main`
moves only past `close`'s checks, and with `REVIEW=1` only to what a maintainer approved.

That leaves an agent harness one command to keep for a human. With the hook, `wl close` is the
only road to `main`: the harness puts it to a human, and stops its agents from taking another,
by setting `WL_COMMAND` (a signal, not a credential), skipping the hooks (`--no-verify`,
`core.hooksPath`) or reaching `origin` past `git`, as with `gh api`. Its agents branch,
rewrite, push and propose on their own, and `main` moves only when a human lands.

## Modes

The environment holds modes, and the settings a project or machine keeps for one command; a CLI
option takes precedence over its environment form. An option with no environment form is chosen
for one run: its [mani task](#running-with-mani) takes it as a variable. A command that takes
no `--local` or `--json` refuses `LOCAL=1` or `JSON=1` too, except `env`, which shows the modes
and so refuses none. One that takes no `--upstream` leaves `UPSTREAM=1` aside, but `graft` and
`close` refuse it: they act as maintainer of the repository `gh` runs on.

| Environment      | Option                | Effect                                                                                                                                                                                                  |
| ---------------- | --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `APPLY=1`        | `--apply`             | Rewrite, land or delete; without it, print the same marked `(dry-run)`. `push` and `up` always fast-forward, and `close` always deletes a landed workline.                                              |
| `GH=0`           | `--no-gh`             | Run without GitHub, as when it fails or costs too much: no `gh` call, `git` and `origin` as usual. `pr` and `checks` refuse.                                                                            |
| `LOCAL=1`        | `--local`             | Run without the network: no fetch, push or `gh` call.                                                                                                                                                   |
| `BRANCH=<w>`     | `<w>`                 | Act only where `<w>` is checked out; elsewhere print nothing. `branch`, `up` and `graft` move to `<w>`, `up` saying what blocks it, and `news` reads `main` anyway.                                     |
| `JSON=1`         | `--json`              | Print one JSON object on a single line, `null` where text prints `-`.                                                                                                                                   |
| `BIN=1`          |                       | Discard uncommitted and untracked files: `rebase`, `sign`, `undo`, `graft`, a resetting `up` with `APPLY=1`; `branch`, `treeat`, `close`, a switching `up`, always.                                     |
| `REVIEW=1`       | `--review`            | `close`: land only a pull request a maintainer approved at a commit that changes `main` as its tip does.                                                                                                |
| `INDIVIDUAL=1`   | `--individual`        | `ready`: push and check one commit at a time on its pull request, taking a draft out of draft or opening it ready for review first. Left aside under `LOCAL=1` or `GH=0`, where `--individual` refuses. |
| `UPSTREAM=1`     | `--upstream`          | Work from a fork on its parent: `gh` runs there on the fork's pull requests, `up` syncs the fork's `main` first, and commits need no signature.                                                         |
| `GH_PR_USER=<u>` |                       | `pr` and `ready`: open pull requests, and `pr` edits them, as `gh auth token --user <u>`.                                                                                                               |
|                  | `--onto main\|branch` | `rebase`: stop after `origin/<w>` instead of rebasing onto `origin/main`.                                                                                                                               |
|                  | `--remote`            | `branch`: switch only where `<w>` already exists locally or on `origin`.                                                                                                                                |
|                  | `--no-merge`          | `close`: abandon and discard the workline with its commits.                                                                                                                                             |
|                  | `--wait`              | `checks`: wait until running or pending checks finish.                                                                                                                                                  |
|                  | `--replace-closes`    | `pr`: replace existing `Closes` lines instead of keeping them.                                                                                                                                          |
|                  | `--draft`             | `pr`: return an open PR to draft.                                                                                                                                                                       |
|                  | `--closes <list>`     | `pr` and `ready`: comma- or space-separated issues to add as `Closes` lines.                                                                                                                            |

## Commands

`wl --help` lists the commands and `wl <command> --help` the options of one.
`wl -C <path> <command>` runs as if started in `<path>`, as `git -C` does; each further `-C`
resolves from the one before. It comes before the command only.

- `status`: branch, dirty count, ahead/behind upstream (`line`: `!PUSH` when never pushed,
  `!GONE` when its upstream was deleted, `!HEAD` when detached) and `origin/main` (`main`), and
  open pull request (`pr`, `!PR` when a workline has none). The `pr` line adds `draft`, and
  `approved` or `changes requested`, when the pull request is a draft or has that review
  (`pr wl#12 draft approved`).
- `dirty`: short status of the working tree.
- `files`: files changed over `origin/main` and not yet pushed, with their git status letters.
- `ds`: diff stat of the branch against `origin/main` (`--worktree` includes uncommitted
  changes from the merge base).
- `branch`: switch to `<w>`, tracking `origin/<w>` if present or creating it from
  `origin/main`.
- `up`: fetch and fast-forward to upstream; `--apply` resets a diverged branch; a branch whose
  upstream is gone returns to `main` once landed; `up <w>` joins `<w>` from a clean `main`, and
  says which branch blocks it. Saves `origin/<w>` in `refs/wl/lease/<w>` as the lease for
  rewrites. `--upstream` first syncs `origin`'s `main` on GitHub from the fork's parent, and
  notes `origin/main synced` on a workline.
- `graft`: take pull request `<n>` on `main`, as one from a fork, onto the new workline `<w>`:
  open `<w>` on `origin` at the merge-base of `origin/main` and the head commit it names,
  retarget `<n>` onto it, fast-forward `<w>` to that head, which marks `<n>` merged, and switch
  to `<w>`. A `<w>` behind `origin/main` is left for `rebase`. Its commits come as their author
  made them, for `ready`, or `sign` before `pr`, to re-sign those the maintainer cannot verify.
- `fixup`, `amend`, `squash`: commit what `ready` folds into a commit over `origin/main`, the
  target: the staged changes as a `fixup!` or `squash!`, or a new message with any staged
  changes as an `amend!`. `<target>` is an abbreviated commit hash, alone or leading a line of
  the list, and ends the command line: the words after it are not read. With no target, the
  command takes the only commit there, else lists them as `<sha>  # <subject>`, a line safe to
  run whole, as bash completion does. A `fixup!`, `squash!` or `amend!` is never a target, nor
  a commit whose subject an earlier one has: `ready` folds by subject, into the earlier one.
- `rebase`: replay onto `origin/<w>` (saving the lease), then onto `origin/main` (unless
  `--onto branch`). Never pushes.
- `reset`: discard uncommitted changes, keeping ignored files; the dry run lists them.
- `push`: push the workline to `origin` and track it; `--apply` force-pushes a rewritten branch
  with the saved lease. It refuses unsigned commits `origin/<w>` lacks, but from a fork with
  `--upstream`.
- `pr`: open or update the workline's pull request (draft by default). Requires the branch to
  be on `origin/main`, signed and pushed. `--upstream` opens it on the parent from the fork's
  `<w>`, needing no signature but `origin/main` up to the parent's `main`.
- `ready`: fold `fixup!`/`squash!`/`amend!` commits, add missing workline tags and sign from
  the first unsigned or invalid commit, in one autosquash rebase on `origin/main`, push with
  lease where the tip differs from `origin/<w>`, update the PR body, and mark it ready, ending
  with `<w> ready`.
  - With no pull request open, it pushes and tracks a workline never pushed, as `push` does,
    and opens the pull request ready for review, as `pr` does with `--closes` and `GH_PR_USER`,
    ending with `<w> opened for review`.
  - With `--no-gh` it ends with `<w> pushed`; with `--local` it rewrites locally only, ending
    with `<w> folded`. Both refuse `--closes` with issues, and `--individual`.
  - The dry run lists `fold <sha> <subject>` for each commit to fold, `tag <sha> <subject>` for
    each to tag and `sign <sha> <subject>` for each other unsigned one, tries the rewrite
    unsigned in a throwaway worktree, and says `<w> signed (dry-run)` when it would rewrite and
    sign, and `<w> pushed (dry-run)` when it would push. It lists the commits a push would
    replace on `origin`, as `push` does.
  - `--individual` moves the pull request through each commit whose checks have not passed,
    waiting for them, then to the tip, so each commit lands checked; it takes a draft out of
    draft or opens it ready for review first, so checks that skip drafts run on every commit.
    The dry run lists the commits as `step <subject>`, and each step says how many of its
    checks passed and how many were skipped. The walk stops at the first commit that fails or
    has no checks where it has workflows, leaving the pull request there; run again, it goes on
    from there. A commit before the first one a fold, tag or signature rewrites stays as it is,
    with its checks.
  - While a commit is unchecked, the body lists every commit as a task, written once before the
    first push: `[x]` where checks had already passed, `[ ]` where they had not. `Closes` lines
    stay. The walk leaves that list when it stops, and the next run rewrites it from what is
    unchecked then; when the walk finishes, the plain subject lines replace it. With nothing
    unchecked, that edit is skipped. An edit `gh` refuses stops the walk before the branch
    moves.
  - `--upstream` opens or marks the fork's pull request ready on the parent, needing no
    signature (signing as git's config says) but `origin/main` up to the parent's `main`; it
    refuses `--individual`.
- `checks`: print open PR number, URL, draft, review state, whether the patch changed since
  review, closed issues, and check state. Exits 1 when a check failed or changes are requested.
- `sign`: re-sign locally from the first unsigned or invalid commit.
- `undo`: put back what the last command to move the workline or `origin/<w>` moved: its tip,
  `origin/<w>` and the lease, as they were. `rebase`, `sign`, `ready`, `fixup`, `amend`,
  `squash`, `up` and `push` are undone so, and a rebase handed off as
  `conflicts, rebase by hand` too. On `main`, it puts back the tip an `up` moved. The dry run
  lists the commits it takes `out` and brings `back`, `origin out` and `origin back` where
  `origin/<w>` moves otherwise. It moves `origin/<w>` back only while it is where that command
  left it, deleting it after a first push, and puts back what it moved when a step fails. It
  saves what it leaves, in `refs/wl/undo/<branch>`, so that undo again redoes. The pull
  request's state stays: after `ready`, it says `pull request unchanged`. `close` and `prune`
  drop the slot with the lease.
- `close`: delete a landed workline locally and on `origin`, close its PR/issues, and switch to
  `main`. `--apply` first fast-forwards `origin/main` if the PR is at tip, not draft, without
  changes requested, and checks passed or none where its tip has no GitHub workflows (or with
  `--no-gh`, if nothing remains for `ready`); with `--review`, also approved by a maintainer at
  a commit that changes `main` as the tip does.
- `prune`: delete `origin` branches at the tip of a merged pull request (with `--no-gh`,
  landed), never `archive/*`, and local branches that are landed. A local branch gone upstream
  with commits not landed is kept.
- `branches`: list live branches (excluding `main`, `archive/*`, and prunable branches) with
  their latest PR, adding `draft` when it is one.
- `news`: commits on `main` since local midnight.
- `tips`: print `<head>` or `<base>..<tip>` (10-char SHAs) with `dirty` and `unpushed` markers.
- `treeat`: detach `HEAD` at the commit named in a `tips` line.
- `worklog`: commits of the current workline over `origin/main`.
- `history`: every commit of the repository, newest first.
- `patch`: unified diff from merge base with `origin/main` to the working tree (`--prefix`
  prepends a directory to paths). Only the diff goes to stdout, nothing when there is none;
  errors go to stderr.
- `env`: versions of `wl`, `python`, `git` and `gh` (`-` when `gh` is not found or fails), and
  the modes set in the environment (`--env` prints the modes alone, running no tool). Local
  only, touching no repository or network.
- `commit-msg`: git `commit-msg` hook handler that appends the workline tag to commit subjects.
- `completion`: print the shell completion script (`bash`).

To run a command across many repositories at once, see [Running with mani](#running-with-mani).

## Outputs and recovery

Exit codes let commands chain with `&&`:

- `0`: work can go on — done, nothing to do (`-`, out of `BRANCH=<w>` scope, or a branch kept
  by policy), or a clean dry-run preview ready for `--apply`.
- `1`: something failed or requires you — error, refusal, conflict, failed check or requested
  changes, partial cleanup failure, or a `push` or `up` that cannot proceed without `--apply`.
- `2`: a command line or mode `wl` cannot run, said on stderr.

`-` means nothing to do; off `BRANCH=<w>`, but for an `up` blocked from joining, and for an
empty `patch`, nothing is printed. A push passes on what `origin` says, but for GitHub's banner
offering a pull request for a new branch: it says `!PR` instead, on a line of its own. What
each other output asks for next is in the [`wl` skill](skills/wl/SKILL.md#outputs), for people
and agents alike.

## Commit grammar

A commit subject may begin with an autosquash prefix (`fixup! `, `squash! `, or `amend! `) and
end, after a space, with its tag in brackets: `[<name>]`, where `<name>` matches
`[a-z0-9][a-z0-9._-]*`. Optional repo issue references follow the name, separated by spaces:
`[<name> #12 #34]`. Brackets holding anything else, or with no space before them (`argv[1]`),
are plain text.

- `wl commit-msg <file>` appends `[<branch>]` to a commit subject on a workline branch (turning
  a trailing `[#12]` into `[<branch> #12]`), leaving `main`, merges,
  `fixup!`/`squash!`/`amend!` commits, and already-tagged subjects alone.
  [`hooks/commit-msg`](hooks/commit-msg) runs it as git's hook:
  `git config core.hooksPath hooks` in this repository, or a copy in any other's hooks. Without
  it, `wl ready` adds the tags.
- Standalone tags `[fix]` and `[bonus]`, an unrelated fix or improvement of one commit riding
  along on a workline, are kept as-is: in `--json`, they set `tag` while `workline` is `null`.
- A `Mechanical` trailer (`Mechanical: <reason>`) marks a commit that makes no substantive
  change to what its files say (such as formatting or a path rewrite). In `--json`,
  `mechanical` is `true`.

## JSON contract (`--json`)

Each command prints one compact JSON object on a single line, with `null` where text prints
`-`, and for a `patch` with no diff. Its exit code is that of the text output; an error prints
plain text in place of the object.

Every commit object (`up`, `news`, `worklog`, `history`) carries its parsed grammar facts:

```text
{
  "sha": str,
  "subject": str,
  "fixup": "fixup!"|"squash!"|"amend!"|null,
  "tag": str|null,
  "issues": [str],
  "workline": str|null,
  "mechanical": bool
}
```

`subject` has any leading `fixup!`/`squash!`/`amend!` prefix and trailing tag removed;
`workline` is `null` with no tag or with `[fix]` or `[bonus]`.

`status`:

```text
{
  "branch": str|null,
  "dirty": int,
  "line": [ahead, -behind]|"unpushed"|"gone"|null,
  "main": [ahead, -behind]|null,
  "pr": {
    "name": str,
    "draft": bool,
    "review": "approved"|"changes requested"|null
  }|null
}
```

`dirty`:

```text
{
  "files": [
    {
      "path": str,
      "code": str,
      "from"?: str
    }
  ]
}
```

`files`:

```text
{
  "files": [
    {
      "path": str,
      "main": str,
      "push": str
    }
  ]
}
```

`ds`:

```text
{
  "files": [
    {
      "path": str,
      "add": int|null,
      "del": int|null
    }
  ]|null
}
```

`up`:

```text
{
  "branch": str|null,
  "outcome": str,
  "note": str|null,
  "commits": [commit],
  "dropped"?: [commit]
}
```

(`"dropped"` is present when `outcome == "reset"`.)

`checks`:

```text
{
  "branch": str|null,
  "number": int|null,
  "url": str|null,
  "draft": bool|null,
  "checks": {
    "state": str,
    "names": [str],
    "passed"?: int,
    "skipped"?: int
  }|null,
  "review": str|null,
  "since": "changed"|"unchanged"|null,
  "closes": [str]|null
}
```

(`"passed"` and `"skipped"`, how many checks passed and how many were skipped, are present when
`state == "passed"`.)

`branches`:

```text
{
  "branches": [
    {
      "name": str,
      "local": bool,
      "origin": bool,
      "pr"?: {
        "number": int,
        "state": str,
        "draft": bool
      }|null
    }
  ]
}
```

`news`:

```text
{
  "branch": "main",
  "commits": [commit]
}
```

`worklog`:

```text
{
  "branch": str|null,
  "base": str|null,
  "commits": [
    {
      ...commit,
      "trailers": {
        key: [str]
      },
      "files": [str]
    }
  ]
}
```

`history`:

```text
{
  "commits": [
    {
      ...commit,
      "time": int,
      "files": [str]
    }
  ]
}
```

`patch`:

```text
{
  "base": str|null,
  "patch": str|null
}
```

`env`:

```text
{
  "wl": str|null,
  "python": str,
  "git": str,
  "gh": str|null,
  "env": {
    name: value
  }
}
```

`env --env` keeps `env` alone.

## Tests

`tests/run` runs the suite with `wl` traced, passing its arguments to `unittest`, and prints
how many lines of `wl/` ran. Each test runs in a process of its own, on one worker a core, at
most 16, and the output of each test that fails is printed. The traced `wl` waits less between
two looks at a pull request. Once every test passes, it lists each line no test ran as
`wl/<file>.py:<n>: <line>`. It exits 0 only when every test passes and every line runs, and CI
runs it on each pull request.

`# pragma: no cover` is for code that runs only outside the traced `wl`, as `ready`'s rebase
editor does, marking the line and the block it opens; its reason follows it on the line, and
review asks why for each new one. A failure of `git` or `gh` needs none: it stops `wl` with
exit 1. Where stopping would leave work half done, the code handles it, and a test has it fail.
`walk` in `tests/test_faults.py` fails each `git` call of a command in turn, then finishes the
command: a new one gets a walk, and a call it goes on without is named there.

## Layout

| Path                    | Role                                                                                                              |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `bin/wl`                | Runs `wl` directly from a checkout without installing                                                             |
| `hooks/commit-msg`      | The `commit-msg` hook, for this repository or any other                                                           |
| `hooks/pre-push`        | The `pre-push` hook guarding `main`, for this repository or any other                                             |
| `install.sh`            | Interactive installer and updater                                                                                 |
| `wl/cli.py`             | CLI options, environment modes, and command dispatch                                                              |
| `wl/version.py`         | Version `wl --version` prints, from `git describe`                                                                |
| `wl/modes.py`           | Modes read from the environment, in the order of the [Modes](#modes) table                                        |
| `tasks.yaml`            | Workline tasks for `mani`                                                                                         |
| `wl/usage.py`           | Help text, derived from each command's docstring and options                                                      |
| `wl/completion.py`      | Shell completion script generator (`wl completion`)                                                               |
| `wl/commands/inspect/`  | Read-only commands (`status`, `dirty`, `files`, `ds`, `news`, `tips`, `worklog`, `history`, `patch`, `env`)       |
| `wl/commands/sync/`     | Local commands (`branch`, `up`, `graft`, `fixup`, `amend`, `squash`, `rebase`, `reset`, `sign`, `undo`, `treeat`) |
| `wl/commands/publish/`  | Publishing and review (`push`, `pr`, `ready`, `checks`)                                                           |
| `wl/commands/land/`     | Landing and cleanup (`close`, `prune`, `branches`)                                                                |
| `wl/refs.py`            | Commit grammar, `commit-msg` hook, and rebase todo rewriter                                                       |
| `wl/git.py`, `wl/gh.py` | `git` and `gh` wrappers, leases, undo slots and pull request state                                                |
| `wl/workline.py`        | The checked-out workline and what its commits still need                                                          |
| `wl/plan.py`            | What a command decides: a refusal, or the steps to take                                                           |
| `wl/snapshot.py`        | The workline and its origin, read once for a command to decide on                                                 |
| `wl/runner.py`          | Takes the steps a command decided, or says them without `--apply`                                                 |
| `wl/parse.py`           | Parsers of `git`'s machine-readable output                                                                        |
| `wl/output.py`          | Text and JSON output formatting                                                                                   |
| `skills/wl/SKILL.md`    | Standalone agent skill: how to run a workline and recover                                                         |
| `tests/`                | Command-level test suite, run with `tests/run`                                                                    |

## Running with mani

[`tasks.yaml`](tasks.yaml) has a [mani](https://github.com/alajmo/mani) task for each command,
to run a step over every repository of a tree. `fixup`, `amend` and `squash` have none: each
names a commit of one repository. Put `bin` on `PATH` and import it by its path from the
`mani.yaml` of the tree:

```yaml
import:
  - wl/tasks.yaml
```

```sh
mani run --all status
mani run --all up BRANCH=login
mani run --all pr APPLY=1 api=12,13 web=34
```

- `mani` runs the same command in every selected repository and passes task arguments
  (`APPLY=1`, `BRANCH=login`, …) as environment variables. `BRANCH=<w>` lets you run a step
  across the whole tree: checkouts on `<w>` run it and all others print nothing (`branch` and
  `up` move checkouts onto `<w>`, and `up` says which branch blocks a join). `pr` and `ready`
  take the issues to close by project name.
- A task turns the variables of an option into the option: `ONTO=branch` into `--onto branch`,
  `MERGE=0` into `--no-merge`, `WAIT=1` into `--wait`, `ALL=1` into `--replace-closes`,
  `DRAFT=1` into `--draft` and `REMOTE=1` into `--remote`.
- A table lists only the checkouts and columns with something to say.
- `mani run --all patch BRANCH=<w> > <file>` writes the workline as one patch, its paths from
  the tree root: `git apply` takes it there with the checkouts on its base, `git apply -R` with
  them on `<w>`.
- `ml` is a composite `mani` task that switches to `main` and runs `up` (`branch BRANCH=main`,
  then `up`; `APPLY=1` resets a diverged `main`).
- `BIN: "1"` in the `env` of a project of generated files discards its local changes before a
  step.
- `mani` runs nothing while an imported file is missing: clone `wl` before the first
  `mani sync`.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) is for contributors and maintainers alike: what a pull
request needs, and how one from a fork is grafted onto a workline and lands.

<p align="center">
  <a href="#tests"><img src="https://img.shields.io/badge/coverage-100%25-brightgreen.svg" alt="Coverage: 100%"></a>
  <a href="COPYING.LESSER"><img src="https://img.shields.io/badge/license-LGPLv3%2B-blue.svg" alt="License: LGPL-3.0-or-later"></a>
</p>

## Notice for enterprise-R members and bots

This repository is public. Anyone working here follows the stricter public-repository rule at
`r/docs/system/git.md`.
