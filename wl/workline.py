"""The checked-out workline: its branch, and what its commits over origin/main still need."""

import re
import subprocess
import sys

from . import git, refs
from .plan import Plan, Refusal

# What %G? prints for a good signature, its signer trusted or not.
SIGNED = ("G", "U")


def checked_out():
    """Return (branch, None) for a checked-out workline, or (None, decision)."""
    branch = git.head_branch()
    if not branch:
        return None, Refusal("detached")
    if branch == "main":
        return None, Plan()
    if not refs.NAME.fullmatch(branch):
        return None, Refusal(f"{branch} not a workline name")
    return branch, None


def current():
    """checked_out for a command that does not decide: (None, exit_code) once said why."""
    branch, decision = checked_out()
    if not decision:
        return branch, None
    refused = isinstance(decision, Refusal)
    print(*decision.lines if refused else "-", sep="\n")
    return None, int(refused)


def fetch(*args):
    """Fetch, or print fetch failed under git's error. Returns True on success."""
    if git.fetch(*args):
        return True
    print("fetch failed")
    return False


def need_push(done):
    """Stop wl unless a push was done, git's error on stderr."""
    git.need(done, "push failed")


def publish(branch, sha, commit, indicate=True):
    """git.push_lease, tracking origin/<branch> and saving its lease. Stops wl when git
    cannot."""
    need_push(git.push_lease(branch, sha, commit, indicate))
    # Pushed already: a failure to track it must not lose the lease, which the next push needs.
    tracked = git.track(branch)
    save_pushed(branch)
    git.need(tracked, f"{branch} pushed, not tracked")


def save_pushed(branch):
    """Save the lease of branch, just pushed, or stop wl saying that it was."""
    try:
        git.save_lease(branch)
    except git.Failed:
        raise git.Failed(f"{branch} pushed, lease not saved") from None


def delete_branch(branch, sha):
    """Delete branch when it is still at sha, else keep it, saying so. Returns True when
    deleted."""
    try:
        moved = git.rev_parse(git.head_ref(branch)) != sha
    except git.Failed:
        print(f"{branch} not deleted")
        return False
    if moved:
        print(f"{branch} moved locally, kept")
        return False
    if not git.do("branch", "--quiet", "-D", branch):
        print(f"{branch} not deleted")
        return False
    return True


def has_commits(tip):
    """True if tip has commits over origin/main."""
    return int(git.read("rev-list", "--count", f"{git.ORIGIN_MAIN}..{tip}")) > 0


def commits(tip):
    """[sha, subject] of each commit of origin/main..tip, oldest first."""
    log = git.read("log", "--reverse", "--format=%H %s", f"{git.ORIGIN_MAIN}..{tip}")
    return [line.partition(" ")[::2] for line in log.splitlines()]


def since_review(reviewed, tip):
    """How tip changes origin/main next to the commit reviewed: "unchanged" or "changed", ""
    with none reviewed, or None when that commit cannot be fetched."""
    if not reviewed:
        return ""
    if reviewed == tip:
        return "unchanged"
    fetched = git.ok("cat-file", "-e", reviewed) or git.do(
        "fetch", "--quiet", "--no-auto-maintenance", "origin", reviewed
    )
    if not fetched:
        return None
    if not all(git.stdout("merge-base", git.ORIGIN_MAIN, sha) for sha in (reviewed, tip)):
        return "changed"
    return "unchanged" if git.patch_id(reviewed) == git.patch_id(tip) else "changed"


def warn_dirty():
    """Warn when the working tree has uncommitted or untracked changes."""
    if git.dirty():
        print("warning: dirty checkout!")


def unsigned(tip, known=None):
    """The commits of origin/main..tip, but those in known, lacking a good signature, oldest
    first."""
    revs = [f"{git.ORIGIN_MAIN}..{tip}", *([f"^{known}"] if known else [])]
    log = git.read("log", "--reverse", "--format=%H %G?", *revs)
    commits = (line.split() for line in log.splitlines())
    return [sha for sha, mark in commits if mark not in SIGNED]


def fixups(tip):
    """List `fold <sha> <subject>` of fixup!, squash!, and amend! commits over origin/main."""
    rev = f"{git.ORIGIN_MAIN}..{tip}"
    log = git.read("log", "--reverse", "--format=fold %h %s", rev)
    return [
        line for line in log.splitlines() if re.match(r"fold \S+ (fixup|squash|amend)!", line)
    ]


def untagged(tip):
    """List `tag <sha> <subject>` of commits over origin/main missing a workline tag."""
    rev = f"{git.ORIGIN_MAIN}..{tip}"
    log = git.read("log", "--reverse", "--format=pick %h %s", rev)
    return [
        "tag " + line.removeprefix("reword ")
        for line in refs.todo(log.splitlines())
        if line.startswith("reword ")
    ]


def rebase(branch, *args):
    """Rebase as args say. When it stops, abort and say why: its conflicts, or git's error.
    Returns False then. Interrupted, it aborts too."""
    git.save_lease(branch)
    try:
        p = git.run("rebase", "--quiet", *args, stderr=subprocess.PIPE)
        if p.returncode == 0:
            return True
        conflicts = git.read("diff", "--name-only", "--diff-filter=U")
    except BaseException:
        git.attempt("rebase", "--abort")
        raise
    git.attempt("rebase", "--abort")
    if conflicts:
        git.HANDED_OFF.add(branch)
        print(f"{branch} conflicts, rebase by hand")
    else:
        print(p.stderr.rstrip(), file=sys.stderr)
        print(f"{branch} not rebased")
    return False
