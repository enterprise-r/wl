"""treeat: detach HEAD at the commit named in a line of tips."""

from ... import git

OPTS = {"--tip"}


def run(opts):
    if not opts.tip:
        print("tip is required")
        return 1
    if "\n" in opts.tip:
        print("duplicate entry")
        return 1
    tip, was_dirty = _parse(opts.tip)
    if not tip:
        print(f"bad tip: {opts.tip}")
        return 1

    sha = git.rev_parse(f"{tip}^{{commit}}")
    if not sha:
        if not git.do("fetch", "--atomic", "--quiet", "--no-auto-maintenance", "origin"):
            print("fetch failed")
            return 1
        sha = git.rev_parse(f"{tip}^{{commit}}")
    if not sha:
        print(f"{tip} not found")
        return 1

    git.wipe(opts.bin)
    if not git.tracked_clean():
        print("dirty")
        return 1
    note = " (manifest dirty)" if was_dirty else ""
    if git.rev_parse("HEAD") == sha:
        print(f"-{note}")
        return 0
    if not git.do("switch", "--quiet", "--detach", sha):
        print(f"{tip} blocked")
        return 1
    print(f"{git.rev_parse(sha, '--short=10')}{note}")
    return 0


def _parse(line):
    """(tip, was dirty) of `[<project> |] [<base>..]<tip> [dirty] [unpushed]`; no tip when the
    line is anything else."""
    ref, *marks = line.split("|", 1)[-1].split() or [""]
    if not set(marks) <= {"dirty", "unpushed"}:
        return None, False
    return ref.rsplit("..", 1)[-1], "dirty" in marks
