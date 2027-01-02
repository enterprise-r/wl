"""reset: list or discard uncommitted changes, keeping ignored files."""

from ... import git
from ...output import done

OPTS = {"--apply"}


def run(opts):
    status = git.read("status", "--porcelain", "--untracked-files=normal")
    if not status:
        print("-")
        return 0
    if opts.apply:
        git.wipe(True)
        if git.dirty():
            print("reset failed")
            return 1
    else:
        print(status.rstrip("\n"))
    done("reset", opts.apply)
    return 0
