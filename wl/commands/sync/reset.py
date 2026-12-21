"""reset: list or discard uncommitted changes, keeping ignored files."""

from ... import git
from ...output import done

OPTS = {"--apply"}


def run(opts):
    status = git.stdout("status", "--porcelain", strip=False)
    if not status:
        print("-")
        return 0
    if opts.apply:
        git.wipe(True)
    else:
        print(status.rstrip("\n"))
    done("reset", opts.apply)
    return 0
