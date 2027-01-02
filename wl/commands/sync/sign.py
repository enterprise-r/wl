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
    tip = git.rev_parse(git.head_ref(b))
    unsigned = workline.unsigned(tip) if tip else []
    if not unsigned:
        print("-")
        return 0
    first = unsigned[0]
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
