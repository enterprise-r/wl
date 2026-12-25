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

OPTS = {"--apply", "--local", "--no-gh", "--individual", "--upstream"}
AUTOSQUASH = ("rebase", "--quiet", "-i", "--autosquash")
FOLD_STEP = re.compile(r"^(?:fixup|squash|f|s)\b")


def run(opts):
    if opts.individual and opts.upstream:
        print("ready --individual is for a maintainer, drop UPSTREAM=1")
        return 1
    if opts.individual and not opts.gh:
        print("ready --individual needs gh, drop GH=0")
        return 1
    b, rc = workline.current()
    if rc is not None:
        return rc
    if not opts.local and not workline.fetch("origin"):
        return 1
    if not git.has_ref("origin/main"):
        print("no origin/main")
        return 1
    workline.warn_dirty()
    if not workline.has_commits():
        print("-")
        return 0
    if gh.FORK and not git.is_ancestor(gh.FORK["main"], "origin/main"):
        print(f"origin/main behind {gh.FORK['parent']}'s main, up it")
        return 1
    if not git.is_ancestor("origin/main", "HEAD"):
        print(f"{b} not on origin/main, rebase it")
        return 1
    if not opts.upstream and workline.has_unsigned("origin/main..HEAD"):
        print(f"{b} unsigned, sign it")
        return 1

    pr = gh.open_pr(b, "number,url,isDraft") if opts.gh else {}
    if pr is None:
        print("gh failed")
        return 1
    n, url, draft = str(pr.get("number", "")), pr.get("url"), pr.get("isDraft")
    folds, tags = workline.fixups(), workline.untagged()
    if n:
        print(f"#{n} {url}")
    for line in folds + tags:
        print(line)

    remote = None if opts.local else git.rev_parse(f"refs/remotes/origin/{b}")
    if folds or tags or opts.individual:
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
        tip = _try_fold(b) if folds or tags else "HEAD"
        if not tip:
            return 1
        if opts.individual and not _list_steps(tip):
            return 1
    elif not _apply(b, n, draft, folds or tags, remote, opts):
        return 1
    done(f"{b} ready", opts.apply)
    return 0


def _apply(b, n, draft, rewrites, remote, opts):
    """Rewrite and push what is not ready, one commit at a time when individual, and mark the
    pull request n, if any. Signs, but under upstream as git's config says. Returns False once
    said why it could not."""
    if not git.tracked_clean():
        print("dirty")
        return False
    if rewrites:
        git.save_lease(b)
        if not _fold_and_tag(b, () if opts.upstream else ("--gpg-sign",)):
            return False
        if remote and not opts.individual and not workline.push_lease(b, remote):
            return False
    if opts.individual:
        draft = _step(b, n, remote, draft)
        if draft is None:
            return False
    return not n or _mark_ready(n, draft)


def _commits(tip):
    """[sha, subject] of each commit of origin/main..tip, oldest first."""
    log = git.stdout("log", "--reverse", "--format=%H %s", f"origin/main..{tip}") or ""
    return [line.partition(" ")[::2] for line in log.splitlines()]


def _unchecked(commits):
    """The commits whose checks have not passed. None once said gh failed."""
    passed = gh.passed([sha for sha, _ in commits])
    if passed is None:
        print("gh failed")
        return None
    return [c for c in commits if c[0] not in passed]


def _list_steps(tip):
    """Print each commit --apply would step through, from tip, HEAD as folded and tagged. A
    commit the fold and tags leave as it is keeps its checks."""
    steps = _unchecked(_commits(tip))
    for _, subject in steps or ():
        print(f"step {subject}")
    return steps is not None


def _step(b, n, at, draft):
    """Move origin/<b> from at through each commit over origin/main whose checks have not
    passed, waiting for them to pass on pull request n, then to HEAD. When one is unchecked,
    the body lists every commit as a task first, after n is back in draft and before the first
    push. Pull request n goes back to draft before it is at a commit short of HEAD. Waits first
    for the checks of at, when HEAD has it, so that moving it cancels none. Returns whether it
    is a draft, or None once said where it stopped."""
    if git.is_ancestor(at, "HEAD") and not _settled(b):
        return None
    head = git.rev_parse("HEAD")
    steps = _unchecked(_commits("HEAD"))
    if steps is None:
        return None
    if not draft and any(sha != head for sha, _ in steps):
        if gh.hushed("pr", "ready", n, "--undo").returncode != 0:
            print(f"#{n} not a draft")
            return None
        draft = True
    if not _note_pending(n, steps):
        return None
    for sha, subject in steps:
        print(f"step {subject}", flush=True)
        if sha != at:
            if not workline.push_lease(b, at, sha):
                return None
            at = sha
        pr = _settled(b)
        if pr is None:
            return None
        short = git.stdout("rev-parse", "--short", sha)
        if pr["head"] != sha:
            print(f"#{n} head not at {short}")
            return None
        if gh.checks(pr) == "failed":
            print(f"{b} stopped at {short}, {gh.check_words(pr['checks'])}")
            return None
        if gh.checks(pr) is None and git.has_workflows(sha):
            print(f"{b} stopped at {short}, no checks, its workflows have not run")
            return None
        print(gh.tally(pr["checks"]), flush=True)
    return draft if at == head or workline.push_lease(b, at, head) else None


def _settled(b):
    """The pull request of b once its checks finish, or None once said gh failed."""
    found = gh.pr_states(b)
    pr = gh.settle(b, found[0]) if found else None
    if pr is None:
        print("gh failed")
    return pr


def _try_fold(b):
    """Fold and tag in a throwaway worktree. Returns the fold's tip, or None once said why: no
    worktree, or conflicts, said where."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        worktree = os.path.join(tmp, "w")
        if not git.do("worktree", "add", "--quiet", "--detach", worktree, "HEAD"):
            print("worktree failed")
            return None
        try:
            ok = _fold_and_tag(b, ("--no-gpg-sign",), worktree)
            return git.stdout("-C", worktree, "rev-parse", "HEAD") if ok else None
        finally:
            git.ok("worktree", "remove", "--force", worktree)


def _fold_and_tag(b, signing, trial=None):
    """Fold and tag in one rebase, signing as the rebase args signing say, or in trial, a
    worktree, without git's errors. Returns False when it stops, aborted and said where: its
    conflicts, or git's error."""
    worktree = trial or "."
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", prefix="wl-refs-", suffix=".py", delete_on_close=False
    ) as f:
        f.write(refs.SOURCE)
        f.close()
        python = sys.executable or "python3"
        ok = _autosquash(
            # No hooks: the tree's commit-msg may run wl from the checkout being rebased.
            ("-c", f"core.hooksPath={os.devnull}"),
            signing,
            {
                **os.environ,
                "GIT_SEQUENCE_EDITOR": shlex.join([python, f.name, "todo"]),
                "GIT_EDITOR": shlex.join([python, f.name, "commit-msg"]),
            },
            worktree=worktree,
            show_stderr=not trial,
        )
    if not ok:
        conflicts = git.stdout("-C", worktree, "diff", "--name-only", "--diff-filter=U")
        _print_stopped_step(worktree)
        git.ok("-C", worktree, "rebase", "--abort")
        print(f"{b} conflicts, rebase by hand" if conflicts else f"{b} not rebased")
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
        if run_git(*step).returncode != 0:  # pragma: no cover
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
    if p.returncode != 0 or not p.stdout.strip():  # pragma: no cover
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
    done = _rebase_lines(worktree, "done")
    step = r"([a-z]+)(?: -[Cc])? ([0-9a-f]{7})[0-9a-f]* (?:# )?(.*)$"
    if done and (m := re.match(step, done[-1])):
        print("fold", *m.groups())


def _note_pending(n, steps):
    """List each commit as a task on pull request n, checked where its checks passed, the
    commits in steps unchecked. Returns False once said gh failed. Skips the edit when steps
    is empty."""
    if not steps:
        return True
    body = gh.pr_body(n)
    pending = {sha for sha, _ in steps}
    edited = body is not None and gh.hushed(
        "pr", "edit", n, "--body", gh.new_body(body, [], pending)
    )
    if not edited or edited.returncode != 0:
        print("gh failed")
        return False
    return True


def _mark_ready(n, draft):
    """Update the body from the commits, and take the pull request out of draft."""
    body = gh.pr_body(n)
    edited = body is not None and gh.hushed("pr", "edit", n, "--body", gh.new_body(body, []))
    if not edited or edited.returncode != 0:
        print("gh failed")
        return False
    if draft and gh.hushed("pr", "ready", n).returncode != 0:
        print(f"#{n} still a draft")
        return False
    return True
