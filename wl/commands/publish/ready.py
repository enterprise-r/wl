"""ready: fold fixups, tag, sign, push and mark the pull request ready."""

import os
import re
import shlex
import subprocess
import sys
import tempfile

from ... import gh, git, refs, workline
from ...output import replaced
from ...plan import Plan, Refusal, Step

OPTS = {"--apply", "--closes", "--local", "--no-gh", "--individual", "--upstream"}
AUTOSQUASH = ("rebase", "--quiet", "-i", "--autosquash")
STOPPED_STEP = re.compile(
    r"([a-z]+)(?: -[Cc])? ([0-9a-f]{7})[0-9a-f]* (?:# )?(.*?)(?: [\x01#] empty)?$"
)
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


def unfit(opts):
    if opts.individual and opts.upstream:
        return "ready --individual is for a maintainer, drop UPSTREAM=1"
    needs_gh = "--individual" if opts.individual else "--closes" if opts.closes else None
    return f"ready {needs_gh} needs gh, drop GH=0" if needs_gh and not opts.gh else None


def decide(w, opts):
    b = w.branch
    if why := w.off_main():
        return Refusal(why)
    if w.has_merges():
        return Refusal(f"{b} has merge commits, rebase it")
    pr = w.pr if opts.gh else {}
    remote = None if opts.local else w.remote
    todo = w.fixups() + w.untagged()
    unsigned = [] if opts.upstream else w.unsigned()
    listing = [f"#{pr['number']} {pr['url']}"] if pr else []
    listing += todo + (w.unsigned_lines(unsigned) if unsigned else [])
    rewrites = bool(todo or unsigned)
    publish = not opts.local and (rewrites or remote != w.tip)
    if remote and publish and (refusal := w.lease_refusal()):
        return Refusal(*refusal, listing=listing)
    if pr and not remote:
        return Refusal(f"#{pr['number']} open with no origin/{b}, fetch it", listing=listing)
    if not (rewrites or publish or opts.gh):
        return Plan()

    run = _Run(w, remote, pr, unsigned, opts)
    steps = [Step("", run.check, None if rewrites else run.replaced)]
    if rewrites:
        steps.append(Step("" if opts.upstream else f"{b} signed", run.fold, run.try_fold))
    if opts.individual:
        if not pr:
            steps.append(Step(f"{b} opened for review", run.open_at_first))
        steps.append(Step("", run.walk, run.list_walk))
    elif publish:
        steps.append(Step(f"{b} pushed", run.push))
    if opts.gh and not pr and not opts.individual:
        steps.append(Step(f"{b} opened for review", run.open))
    elif opts.gh:
        steps.append(Step(f"{b} ready", run.mark_ready))
    elif opts.local:
        steps.append(Step(f"{b} folded"))
    return Plan(*steps, listing=listing)


class _Run:
    """What the steps of ready act on, each leaving it for the next: workline b at tip,
    on origin/main at main, origin/<b> at remote, and its pull request n, a draft when draft. A
    dry run moves tip alone, to that of the fold it tried."""

    def __init__(self, w, remote, pr, unsigned, opts):
        self.b, self.tip, self.main = w.branch, w.tip, w.main
        self.remote, self.unsigned = remote, unsigned
        self.n, self.draft = str(pr.get("number", "")), pr.get("isDraft")
        self.issues, self.user, self.indicate = opts.closes, opts.user, not opts.gh
        self.signing = () if opts.upstream else ("--gpg-sign",)
        self.noted = False  # the body lists the commits as tasks

    def check(self):
        """Stop when the checkout is not as it was read, or dirty."""
        there = git.head_branch() == self.b and git.rev_parse(git.head_ref(self.b)) == self.tip
        git.need(there, f"{self.b} changed locally, run ready again")
        git.need(git.tracked_clean(), "dirty")

    def replaced(self):
        """List what a push of tip replaces on origin."""
        if not self.remote or git.is_ancestor(self.remote, self.tip):
            return []
        return replaced(self.remote, self.tip)

    def fold(self):
        """Fold, tag and sign in place."""
        git.save_lease(self.b)
        yield from _fold_and_tag(self.b, self.main, self.signing, self.unsigned)
        self.tip = git.rev_parse(git.head_ref(self.b))

    def try_fold(self):
        """Fold, tag and rewrite the unsigned commits in a throwaway worktree, then list what
        its push replaces."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            worktree = os.path.join(tmp, "w")
            try:  # a failing post-checkout hook leaves the worktree added
                added = git.do("worktree", "add", "--quiet", "--detach", worktree, self.tip)
                git.need(added, "worktree failed")
                yield from _fold_and_tag(
                    self.b, self.main, ("--no-gpg-sign",), self.unsigned, worktree
                )
                self.tip = git.read("-C", worktree, "rev-parse", "HEAD").strip()
            finally:
                git.attempt("worktree", "remove", "--force", worktree)
        yield from self.replaced()

    def push(self):
        self._push(self.tip, self.indicate)

    def _push(self, commit, indicate):
        workline.publish(self.b, self.remote, commit, indicate)
        self.remote = commit

    def open(self):
        """Open the pull request ready for review, as user when set."""
        return [self._open(gh.new_body("", self.issues, self.tip))]

    def _open(self, body):
        url = gh.create_pr(self.b, body, False, self.user)
        self.n, self.draft = url.rpartition("/")[2], False
        return url

    def open_at_first(self):
        """Open the pull request, over the first commit when origin has none of tip's."""
        commits, at = workline.commits(self.tip), self.remote
        todo = {sha for sha, _ in _unchecked(commits)} or None
        body = gh.new_body("", self.issues, self.tip, todo)
        if not at or not workline.has_commits(at) or not git.is_ancestor(at, self.tip):
            self._push(commits[0][0], False)
        self.noted = True
        return [self._open(body)]

    def list_walk(self):
        return [f"step {subject}" for _, subject in _unchecked(workline.commits(self.tip))]

    def walk(self):
        """Move origin/<b> through each commit whose checks have not passed, waiting for them
        to pass on the pull request, then to tip. Takes a draft out of draft first, so checks
        that skip drafts run on every commit. When one is unchecked, the body lists every commit
        as a task before the first push. Waits first for the checks of origin/<b>, when tip has
        it, so that moving it cancels none."""
        b, n = self.b, self.n
        self._undraft()
        if git.is_ancestor(self.remote, self.tip):
            gh.settle(b, gh.pr_state(b))
        steps = _unchecked(workline.commits(self.tip))
        if steps and not self.noted:
            self._edit_body({sha for sha, _ in steps})
        for sha, subject in steps:
            yield f"step {subject}"
            if sha != self.remote:
                workline.need_push(git.push_lease(b, self.remote, sha))
                workline.save_pushed(b)
                self.remote = sha
            pr = gh.settle(b, gh.pr_state(b))
            short = git.rev_parse(sha, "--short")
            git.need(pr["head"] == sha, f"#{n} head not at {short}")
            failed = gh.checks(pr) == "failed"
            git.need(not failed, f"{b} stopped at {short}, {gh.check_words(pr['checks'])}")
            ran = gh.checks(pr) is not None or not git.has_workflows(sha)
            git.need(ran, f"{b} stopped at {short}, no checks, its workflows have not run")
            yield gh.tally(pr["checks"])
        if self.remote != self.tip:
            self._push(self.tip, True)

    def mark_ready(self):
        """Update the body from the commits, and take the pull request out of draft."""
        self._edit_body()
        self._undraft()

    def _edit_body(self, pending=None):
        body = gh.new_body(gh.pr_body(self.n), self.issues, self.tip, pending)
        edited = gh.hushed("pr", "edit", self.n, "--body", body)
        git.need(edited.returncode == 0, "gh failed")

    def _undraft(self):
        if self.draft:
            undrafted = gh.hushed("pr", "ready", self.n)
            git.need(undrafted.returncode == 0, f"#{self.n} still a draft")
            self.draft = False


def _unchecked(commits):
    """The commits whose checks have not passed."""
    passed = gh.passed([sha for sha, _ in commits])
    return [c for c in commits if c[0] not in passed]


def _fold_and_tag(b, main, signing, unsigned, trial=None):
    """Fold, tag and rewrite the unsigned commits in one rebase onto main, signing as the git
    args signing say, or in trial, a worktree, without git's errors. When it stops, aborts it,
    gives the step it stopped at and stops wl: its conflicts, or git's error, or when the fold
    would leave no commits over main."""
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
            status = _autosquash(main, signing, env, worktree, not trial)
            if status == "ok":
                return
            at, why = _stopped(b, status, worktree, trial)
        except BaseException:
            git.attempt("-C", worktree, "rebase", "--abort")
            raise
    git.attempt("-C", worktree, "rebase", "--abort")
    yield from at
    raise git.Failed(why)


def _stopped(b, status, worktree, trial):
    """The step the fold stopped at, its rebase still open, in a list, and why. Hands it off on
    conflicts, but in trial."""
    if status == "empty":
        return [], f"{b} empty after fold, close --no-merge to discard"
    conflicts = git.read("-C", worktree, "diff", "--name-only", "--diff-filter=U")
    done = git.rebase_state("done", worktree)
    step = done and STOPPED_STEP.match(done[-1])
    if conflicts and not trial:
        git.HANDED_OFF.add(b)
    why = f"{b} conflicts, rebase by hand" if conflicts else f"{b} not rebased"
    return [" ".join(["fold", *step.groups()])] if step else [], why


def _autosquash(main, signing, env, worktree, show_stderr):
    """Run git rebase -i --autosquash onto main, dropping commits a fixup or squash leaves
    empty. Returns 'ok', 'empty' when dropping the last commit would empty the branch, or
    'failed'."""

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

    p = run_git(*AUTOSQUASH, *signing, main)
    while p.returncode != 0 and _is_emptied_fold(worktree):
        nxt = _next_todo(worktree)
        if nxt and FOLD_STEP.match(nxt):
            step = (*AMEND, *signing)
        elif not nxt and not git.read("-C", worktree, "rev-list", "-1", f"{main}..HEAD^"):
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
        or amend[0].strip() != git.read("-C", worktree, "rev-parse", "HEAD").strip()
    ):
        return False
    return (
        not git.read("-C", worktree, "ls-files", "-u")
        and git.ok("-C", worktree, "diff", "--quiet")
        and git.ok("-C", worktree, "diff", "--cached", "--quiet", "HEAD^")
    )


def _next_todo(worktree):
    """The next pending step in git-rebase-todo, or None when none remain."""
    for line in git.rebase_state("git-rebase-todo", worktree) or ():
        if TODO_STEP.match(line.strip()):
            return line.strip()
    return None
