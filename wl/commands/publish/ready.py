"""ready: fold fixups, tag, sign, push and mark the pull request ready."""

import os
import re
import shlex
import subprocess
import sys
import tempfile

from ... import gh, git, refs, workline
from ...output import done, log_replaced

OPTS = {"--apply", "--closes", "--local", "--no-gh", "--individual", "--upstream"}
AUTOSQUASH = ("rebase", "--quiet", "-i", "--autosquash")
AMEND = ("commit", "--quiet", "--amend", "--allow-empty", "--no-edit")
REBASE_CONFIG = (
    # No hooks: the tree's commit-msg may run wl from the checkout being rebased.
    "-c",
    f"core.hooksPath={os.devnull}",
    # The todo as refs and _next_todo read it.
    "-c",
    "rebase.abbreviateCommands=false",
    "-c",
    "rebase.instructionFormat=%s",
    # A fold moves no other branch, the dry run's least of all.
    "-c",
    "rebase.updateRefs=false",
    # A control character marks git's comments, so a message keeps its lines starting with #.
    "-c",
    "core.commentChar=\x01",
)
FOLD_STEP = re.compile(r"^(?:fixup|squash)\b")
TODO_STEP = re.compile(
    r"^(?:pick|reword|edit|squash|fixup|exec|break|drop|label|reset|merge)\b"
)


def run(opts):
    if opts.individual and opts.upstream:
        print("ready --individual is for a maintainer, drop UPSTREAM=1")
        return 1
    needs_gh = "--individual" if opts.individual else "--closes" if opts.closes else None
    if needs_gh and not opts.gh:
        print(f"ready {needs_gh} needs gh, drop GH=0")
        return 1
    b, rc = workline.current()
    if rc is not None:
        return rc
    if not opts.local and not workline.fetch("origin"):
        return 1
    if not git.has_ref(git.ORIGIN_MAIN):
        print("no origin/main")
        return 1
    workline.warn_dirty()
    head = git.rev_parse(git.head_ref(b))
    if not head or not workline.has_commits(head):
        print("-")
        return 0
    if gh.FORK and not git.is_ancestor(gh.FORK["main"], git.ORIGIN_MAIN):
        print(f"origin/main behind {gh.FORK['parent']}'s main, up it")
        return 1
    if not git.is_ancestor(git.ORIGIN_MAIN, head):
        print(f"{b} not on origin/main, rebase it")
        return 1
    if git.stdout("rev-list", "--merges", "-1", f"{git.ORIGIN_MAIN}..{head}"):
        print(f"{b} has merge commits, rebase it")
        return 1

    pr = gh.open_pr(b, "number,url,isDraft") if opts.gh else {}
    if pr is None:
        print("gh failed")
        return 1
    n, url, draft = str(pr.get("number", "")), pr.get("url"), pr.get("isDraft")
    folds, tags = workline.fixups(head), workline.untagged(head)
    unsigned = [] if opts.upstream else workline.unsigned(head)
    if n:
        print(f"#{n} {url}")
    for line in folds + tags:
        print(line)
    if unsigned:
        log = git.stdout("log", "--no-walk=unsorted", "--format=%h %s", *unsigned)
        for line in log.splitlines():
            if not line.partition(" ")[2].startswith(refs.EXEMPT):
                print(f"sign {line}")

    remote = None if opts.local else git.rev_parse(git.remote_ref(b))
    rewrites = bool(folds or tags or unsigned)
    publish = not opts.local and (rewrites or remote != head)
    if remote and publish and (refusal := git.lease_refusal(b, remote, head)):
        print("\n".join(refusal))
        return 1
    if not (rewrites or publish or opts.gh):
        print("-")
        return 0
    if n and not opts.local and not remote:
        print(f"#{n} open with no origin/{b}, fetch it")
        return 1

    if not opts.apply:
        tip = _try_fold(b, head, unsigned) if rewrites else head
        if not tip:
            return 1
        if remote and not rewrites and not git.is_ancestor(remote, head):
            log_replaced(remote, head)
        if rewrites and not opts.upstream:
            done(f"{b} signed", False)
        if publish and not opts.individual:
            done(f"{b} pushed", False)
        if opts.individual and not n:
            done(f"{b} opened for review", False)
        if opts.individual and not _list_steps(tip):
            return 1
    elif not _apply(b, n, draft, rewrites, unsigned, publish, remote, head, opts):
        return 1
    if opts.gh and not n and not opts.individual:
        done(f"{b} opened for review", opts.apply)
    elif opts.gh:
        done(f"{b} ready", opts.apply)
    elif opts.local:
        done(f"{b} folded", opts.apply)
    return 0


def _apply(b, n, draft, rewrites, unsigned, publish, remote, head, opts):
    """Rewrite what is not ready and, when publish, push it with lease over origin/<b> at remote,
    tracking it, or one commit at a time when individual, and mark the pull request n ready.
    With gh and no n, open it ready for review. Signs, but under upstream as git's config says.
    Returns False once said why it could not."""
    if git.head_branch() != b or git.rev_parse(git.head_ref(b)) != head:
        print(f"{b} changed locally, run ready again")
        return False
    if not git.tracked_clean():
        print("dirty")
        return False
    if rewrites:
        git.save_lease(b)
        if not _fold_and_tag(b, () if opts.upstream else ("--gpg-sign",), unsigned):
            return False
        head = git.rev_parse(git.head_ref(b))
        if not opts.upstream:
            done(f"{b} signed", True)
    issues = opts.closes
    if opts.individual:
        at = remote
        opened = not n
        if opened:
            pending = _unchecked(_commits(head))
            if pending is None:
                return False
            if not at or not workline.has_commits(at) or not git.is_ancestor(at, head):
                first = _commits(head)[0][0]
                if not _push(b, at, first, False):
                    return False
                at = first
            todo = {sha for sha, _ in pending} or None
            n, draft = _open(b, head, issues, False, opts, todo), False
            if not n:
                return False
            done(f"{b} opened for review", True)
        if not _step(b, n, at, draft, head, issues, noted=opened):
            return False
        draft = False
    elif publish:
        if not _push(b, remote, head, not opts.gh):
            return False
        done(f"{b} pushed", True)
    if opts.gh and not n:
        return bool(_open(b, head, issues, False, opts))
    return not n or _mark_ready(n, draft, head, issues)


def _push(b, remote, commit, indicate):
    """Push commit as b with lease over origin/<b> at remote, and track it, saying !PR when
    indicate. Returns False once said why it could not."""
    if not workline.push_lease(b, remote, commit, indicate):
        return False
    return git.track(b)  # its failure, git's, passes through


def _open(b, tip, issues, draft, opts, pending=None):
    """Open the pull request of b, its body the commits up to tip (each a task when pending)
    and a Closes line for each of issues, a draft when draft, as opts.user when set, and print
    its URL. Returns its number, or "" once said why gh could not."""
    url = gh.create_pr(b, gh.new_body("", issues, tip, pending), draft, opts.user)
    return url.rpartition("/")[2] if url else ""


def _commits(tip):
    """[sha, subject] of each commit of origin/main..tip, oldest first."""
    log = git.stdout("log", "--reverse", "--format=%H %s", f"{git.ORIGIN_MAIN}..{tip}") or ""
    return [line.partition(" ")[::2] for line in log.splitlines()]


def _unchecked(commits):
    """The commits whose checks have not passed. None once said gh failed."""
    passed = gh.passed([sha for sha, _ in commits])
    if passed is None:
        print("gh failed")
        return None
    return [c for c in commits if c[0] not in passed]


def _list_steps(tip):
    """Print each commit --apply would step through, from tip, HEAD as rewritten. A commit the
    rewrite leaves as it is keeps its checks."""
    steps = _unchecked(_commits(tip))
    for _, subject in steps or ():
        print(f"step {subject}")
    return steps is not None


def _step(b, n, at, draft, head, issues, noted=False):
    """Move origin/<b> from at through each commit over origin/main whose checks have not
    passed, waiting for them to pass on pull request n, then to head. Takes a draft pull
    request out of draft first, so checks that skip drafts run on every commit. When one is
    unchecked, the body lists every commit as a task before the first push, unless noted when
    opening it. Waits first for the checks of at, when head has it, so that moving it cancels
    none. Returns False once said where it stopped."""
    if draft and not _ready(n):
        return False
    if git.is_ancestor(at, head) and not _settled(b):
        return False
    steps = _unchecked(_commits(head))
    if steps is None:
        return False
    if not noted and not _note_pending(n, steps, head, issues):
        return False
    for sha, subject in steps:
        print(f"step {subject}", flush=True)
        if sha != at:
            if not workline.push_lease(b, at, sha):
                return False
            at = sha
        pr = _settled(b)
        if pr is None:
            return False
        short = git.stdout("rev-parse", "--short", sha)
        if pr["head"] != sha:
            print(f"#{n} head not at {short}")
            return False
        if gh.checks(pr) == "failed":
            print(f"{b} stopped at {short}, {gh.check_words(pr['checks'])}")
            return False
        if gh.checks(pr) is None and git.has_workflows(sha):
            print(f"{b} stopped at {short}, no checks, its workflows have not run")
            return False
        print(gh.tally(pr["checks"]), flush=True)
    return at == head or workline.push_lease(b, at, head)


def _settled(b):
    """The pull request of b once its checks finish, or None once said gh failed."""
    found = gh.pr_states(b)
    pr = gh.settle(b, found[0]) if found else None
    if pr is None:
        print("gh failed")
    return pr


def _try_fold(b, head, unsigned):
    """Fold, tag and rewrite the unsigned commits in a throwaway worktree. Returns the fold's
    tip, or None once said why: no worktree, conflicts, or the fold emptying the branch."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        worktree = os.path.join(tmp, "w")
        try:  # a failing post-checkout hook leaves the worktree added
            if not git.do("worktree", "add", "--quiet", "--detach", worktree, head):
                print("worktree failed")
                return None
            ok = _fold_and_tag(b, ("--no-gpg-sign",), unsigned, worktree)
            return git.stdout("-C", worktree, "rev-parse", "HEAD") if ok else None
        finally:
            git.ok("worktree", "remove", "--force", worktree)


def _fold_and_tag(b, signing, unsigned, trial=None):
    """Fold, tag and rewrite the unsigned commits in one rebase, signing as the git args signing
    say, or in trial, a worktree, without git's errors. Returns False when it stops, aborted
    and said where: its conflicts, or git's error, or when the fold would leave no commits over
    origin/main."""
    worktree = trial or "."
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", prefix="wl-refs-", suffix=".py", delete_on_close=False
    ) as f:
        f.write(refs.SOURCE)
        f.close()
        python = sys.executable or "python3"
        sign = shlex.join(["git", *AMEND, *signing])
        env = {
            **os.environ,
            "GIT_SEQUENCE_EDITOR": shlex.join([python, f.name, "todo", sign, *unsigned]),
            "GIT_EDITOR": shlex.join([python, f.name, "commit-msg", b]),
        }
        try:
            status = _autosquash(signing, env, worktree, not trial)
        except BaseException:
            git.ok("-C", worktree, "rebase", "--abort")
            raise
    if status == "ok":
        return True
    if status == "empty":
        print(f"{b} empty after fold, close --no-merge to discard")
    else:
        conflicts = git.stdout("-C", worktree, "diff", "--name-only", "--diff-filter=U")
        _print_stopped_step(worktree)
        if conflicts and not trial:
            git.HANDED_OFF.add(b)
        print(f"{b} conflicts, rebase by hand" if conflicts else f"{b} not rebased")
    git.ok("-C", worktree, "rebase", "--abort")
    return False


def _autosquash(signing, env, worktree, show_stderr):
    """Run git rebase -i --autosquash, dropping commits a fixup or squash leaves empty.
    Returns 'ok', 'empty' when dropping the last commit would empty the branch, or 'failed'."""

    def run_git(*args):
        return subprocess.run(
            ["git", *REBASE_CONFIG, *args],
            cwd=worktree,
            env=env,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )

    p = run_git(*AUTOSQUASH, *signing, git.ORIGIN_MAIN)
    while p.returncode != 0 and _is_emptied_fold(worktree):
        nxt = _next_todo(worktree)
        if nxt and FOLD_STEP.match(nxt):
            step = (*AMEND, *signing)
        elif not nxt and not git.stdout(
            "-C", worktree, "rev-list", "-1", f"{git.ORIGIN_MAIN}..HEAD^"
        ):
            return "empty"
        else:
            step = ("reset", "--quiet", "HEAD^")
        p = run_git(*step)
        if p.returncode != 0:
            break
        p = run_git("rebase", "--continue")
    if p.returncode != 0 and show_stderr:
        lines = [line for line in p.stderr.splitlines() if not line.startswith("hint:")]
        if lines:
            print("\n".join(lines), file=sys.stderr)
    return "ok" if p.returncode == 0 else "failed"


def _is_emptied_fold(worktree):
    """True when the rebase stopped only because a fixup or squash made its commit empty."""
    done = git.rebase_state("done", worktree)
    amend = git.rebase_state("amend", worktree)
    if (
        not done
        or not FOLD_STEP.match(done[-1])
        or not amend
        or amend[0].strip() != git.stdout("-C", worktree, "rev-parse", "HEAD")
    ):
        return False
    return (
        not git.stdout("-C", worktree, "ls-files", "-u", strip=False)
        and git.ok("-C", worktree, "diff", "--quiet")
        and git.ok("-C", worktree, "diff", "--cached", "--quiet", "HEAD^")
    )


def _next_todo(worktree):
    """The next pending step in git-rebase-todo, or None when none remain."""
    for line in git.rebase_state("git-rebase-todo", worktree) or ():
        if TODO_STEP.match(line.strip()):
            return line.strip()
    return None


def _print_stopped_step(worktree):
    done = git.rebase_state("done", worktree)
    step = r"([a-z]+)(?: -[Cc])? ([0-9a-f]{7})[0-9a-f]* (?:# )?(.*?)(?: [\x01#] empty)?$"
    if done and (m := re.match(step, done[-1])):
        print("fold", *m.groups())


def _edit_body(n, tip, issues=(), pending=None):
    """Update pull request n's body from origin/main..tip, adding a Closes line for each of
    issues. Returns False once said why."""
    body = gh.pr_body(n)
    edited = body is not None and gh.hushed(
        "pr", "edit", n, "--body", gh.new_body(body, list(issues), tip, pending)
    )
    if not edited or edited.returncode != 0:
        print("gh failed")
        return False
    return True


def _note_pending(n, steps, tip, issues):
    """List each commit as a task on pull request n, checked where its checks passed, the
    commits in steps unchecked, adding a Closes line for each of issues. Skips the edit when
    steps is empty."""
    return not steps or _edit_body(n, tip, issues, {sha for sha, _ in steps})


def _ready(n):
    """Take pull request n out of draft. Returns False once said why."""
    if gh.hushed("pr", "ready", n).returncode != 0:
        print(f"#{n} still a draft")
        return False
    return True


def _mark_ready(n, draft, tip, issues):
    """Update the body from the commits, adding a Closes line for each of issues, and take the
    pull request out of draft."""
    if not _edit_body(n, tip, issues):
        return False
    return not draft or _ready(n)
