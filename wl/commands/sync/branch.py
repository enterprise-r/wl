"""branch: switch to a workline, opening it from origin/main if new."""

from ... import git, refs, workline

OPTS = set()
WORKLINE = "<w>"
ANY_BRANCH = True  # it moves to <w>


def run(opts):
    b = opts.branch
    if not b:
        print("branch needs a workline")
        return 1
    if not refs.NAME.fullmatch(b):
        print(f"{b} not a workline name")
        return 1
    if opts.remote and not git.has_branch(b):
        if git.on_origin(b) is False:
            return 0
        if not workline.fetch("origin", b):
            return 1
    git.wipe(opts.bin)
    if not _switch(b, opts.remote):
        print(f"{b} blocked")
        return 1
    if b != "main":
        git.save_lease(b)
    print(git.stdout("symbolic-ref", "--short", "HEAD") or "")
    return 0


def _switch(b, fetched):
    """Switch to b: the local branch, else origin's, else a new one from origin/main."""
    if git.has_branch(b):
        return git.do("switch", "--quiet", b)
    if git.ok("switch", "--quiet", b):
        return True
    if not fetched:
        git.fetch("origin", "main")
        if not git.ok(*git.FETCH, "origin", b):
            return git.do("switch", "--quiet", "--no-track", "-c", b, "origin/main")
    return git.do("switch", "--quiet", "-c", b, "--track", f"origin/{b}")
