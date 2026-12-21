"""ready: fold fixups, tag, sign, push and mark the pull request ready."""

import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from ... import gh, git, refs, workline
from ...output import done

OPTS = {"--apply", "--local", "--no-gh"}
AUTOSQUASH = ("rebase", "--quiet", "-i", "--autosquash")
FOLD_STEP = re.compile(r"^(?:fixup|squash|f|s)\b")


def run(opts):
    b, rc = workline.current()
    if rc is not None:
        return rc
    if not opts.local and not git.fetch("origin"):
        return 1
    if not git.has_ref("origin/main"):
        print("no origin/main")
        return 1
    workline.warn_dirty()
    if not workline.has_commits():
        print("-")
        return 0
    if not git.is_ancestor("origin/main", "HEAD"):
        print(f"{b} behind origin/main, rebase it")
        return 1
    if workline.has_unsigned("origin/main..HEAD"):
        print(f"{b} unsigned, sign it")
        return 1

    found = _open_pr(b) if opts.gh else ("", "", "")
    if found is None:
        print("gh failed")
        return 1
    n, url, draft = found
    folds, tags = workline.fixups(), workline.untagged()
    if n:
        print(f"#{n} {url}")
    for line in folds + tags:
        print(line)

    remote = None if opts.local else git.rev_parse(f"refs/remotes/origin/{b}")
    if folds or tags:
        if remote:
            if refusal := git.lease_refusal(b, remote):
                print("\n".join(refusal))
                return 1
        elif opts.gh:
            print(f"{b} not pushed, push it")
            return 1
    elif not opts.gh:
        print("-")
        return 0
    elif remote != git.rev_parse("HEAD"):
        print(f"{b} not pushed, push it")
        return 1

    if opts.gh and not n:
        print(f"{b} has no open pull request")
        return 1

    if not opts.apply:
        if folds and not _try_fold(b):
            return 1
    elif not _apply(b, n, draft, folds or tags, remote):
        return 1
    done(f"{b} ready", opts.apply)
    return 0


def _apply(b, n, draft, rewrites, remote):
    """Rewrite and push what is not ready, and mark the pull request n, if any. Returns False
    once said why it could not."""
    if not git.tracked_clean():
        print("dirty")
        return False
    if rewrites:
        if not _fold_and_tag(b):
            return False
        if remote and not git.push_lease(b, remote):
            return False
    return not n or _mark_ready(n, draft)


def _open_pr(b):
    """(number, url, "true" when a draft) of the open pull request, all empty when there is
    none, or None when gh failed."""
    fields = "number,url,isDraft,isCrossRepository"
    query = gh.FIRST_OWN + r' | "\(.number) \(.url) \(.isDraft)"'
    p = gh.hushed("pr", "list", "--state", "open", "--head", b, "--json", fields, "-q", query)
    if p.returncode != 0:
        return None
    n, url, draft, *_ = [*p.stdout.split(), "", "", ""]
    return n, url, draft


def _try_fold(b):
    """Fold in a throwaway worktree, unsigned. Returns False on conflicts, said where."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        worktree = os.path.join(tmp, "w")
        if not git.do("worktree", "add", "--quiet", "--detach", worktree, "HEAD"):
            return False
        try:
            ok = _autosquash(
                ("-c", "commit.gpgsign=false"),
                (),
                {**os.environ, "GIT_SEQUENCE_EDITOR": ":", "GIT_EDITOR": ":"},
                worktree=worktree,
            )
            if not ok:
                _print_stopped_step(worktree)
                print(f"{b} conflicts, rebase by hand")
            return ok
        finally:
            git.ok("worktree", "remove", "--force", worktree)


def _fold_and_tag(b):
    """Fold, tag and sign in one rebase. Returns False on conflicts, aborted and said where."""
    git.save_lease(b)
    # Write a temp copy of refs.py from memory so rebasing wl's own checkout works.
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", prefix="wl-refs-", suffix=".py", delete_on_close=False
    ) as f:
        f.write(refs.SOURCE)
        f.close()
        python = sys.executable or "python3"
        ok = _autosquash(
            # No hooks: the tree's commit-msg may run wl from the checkout being rebased.
            ("-c", f"core.hooksPath={os.devnull}"),
            ("--gpg-sign",),
            {
                **os.environ,
                "GIT_SEQUENCE_EDITOR": shlex.join([python, f.name, "todo"]),
                "GIT_EDITOR": shlex.join([python, f.name, "commit-msg"]),
            },
            show_stderr=True,
        )
    if not ok:
        _print_stopped_step()
        git.run("rebase", "--abort")
        print(f"{b} conflicts, rebase by hand")
    return ok


def _autosquash(git_args, rebase_args, env, worktree=".", show_stderr=False):
    """Run git rebase -i --autosquash, dropping commits a fixup or squash leaves empty."""

    def run_git(*args):
        return subprocess.run(
            ["git", *git_args, *args],
            cwd=worktree,
            env=env,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )

    p = run_git(*AUTOSQUASH, *rebase_args, "origin/main")
    while p.returncode != 0 and _is_emptied_fold(worktree):
        step = (
            ("commit", "--amend", "--allow-empty", "--no-edit")
            if _next_is_fold(worktree)
            else ("reset", "--quiet", "HEAD^")
        )
        if run_git(*step).returncode != 0:
            break
        p = run_git("rebase", "--continue")
    if p.returncode != 0 and show_stderr and p.stderr:
        sys.stderr.write(p.stderr)
    return p.returncode == 0


def _rebase_lines(worktree, name):
    p = subprocess.run(
        ["git", "rev-parse", "--git-path", f"rebase-merge/{name}"],
        cwd=worktree,
        check=False,
        capture_output=True,
        text=True,
    )
    if p.returncode != 0 or not p.stdout.strip():
        return []
    try:
        return Path(worktree, p.stdout.strip()).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def _is_emptied_fold(worktree):
    """True when the rebase stopped only because a fixup or squash made its commit empty."""
    done = _rebase_lines(worktree, "done")
    if not done or not FOLD_STEP.match(done[-1]):
        return False

    def git_in(*args):
        return subprocess.run(
            ["git", *args], cwd=worktree, check=False, capture_output=True, text=True
        )

    return (
        not git_in("ls-files", "-u").stdout
        and git_in("diff", "--quiet").returncode == 0
        and git_in("diff", "--cached", "--quiet", "HEAD^").returncode == 0
    )


def _next_is_fold(worktree):
    """True when the next pending step is another fixup or squash on the same commit."""
    for line in _rebase_lines(worktree, "git-rebase-todo"):
        s = line.strip()
        if s and not s.startswith("#"):
            return bool(FOLD_STEP.match(s))
    return False


def _print_stopped_step(worktree="."):
    """Print the step an autosquash rebase stopped at."""
    done = _rebase_lines(worktree, "done")
    step = r"([a-z]+)(?: -[Cc])? ([0-9a-f]{7})[0-9a-f]* (?:# )?(.*)$"
    if done and (m := re.match(step, done[-1])):
        print("fold", *m.groups())


def _mark_ready(n, draft):
    """Update the body from the commits, and take the pull request out of draft."""
    body = gh.pr_body(n)
    edited = body is not None and gh.hushed("pr", "edit", n, "--body", gh.new_body(body, []))
    if not edited or edited.returncode != 0:
        print("gh failed")
        return False
    return draft != "true" or gh.hushed("pr", "ready", n).returncode == 0
