"""sign: re-sign from the first unsigned or invalid commit."""

from ... import git, workline
from ...output import done, log_lines

OPTS = {"--apply", "--local"}


def run(opts):
    b, rc = workline.current()
    if rc is not None:
        return rc
    if not opts.local and not workline.fetch():
        return 1
    if not git.has_ref(git.ORIGIN_MAIN):
        print("no origin/main")
        return 1
    first = _first_unsigned(b) if git.has_branch(b) else None
    if not first:
        print("-")
        return 0
    if not git.has_ref(f"{first}^"):
        print("no merge base")
        return 1
    if not opts.apply:
        log_lines("--reverse", "--format=%h %G? %s", f"{first}^..{git.head_ref(b)}")
        done(f"{b} signed", opts.apply)
        return 0
    git.wipe(opts.bin)
    if not git.tracked_clean():
        print("dirty")
        return 1
    if not workline.rebase(b, "--gpg-sign", "-f", f"{first}^"):
        return 1
    done(f"{b} signed", opts.apply)
    return 0


def _first_unsigned(b):
    log = git.stdout(
        "log", "--reverse", "--format=%H %G?", f"{git.ORIGIN_MAIN}..{git.head_ref(b)}"
    )
    commits = (line.split() for line in (log or "").splitlines())
    return next((sha for sha, mark in commits if mark not in workline.SIGNED), None)
