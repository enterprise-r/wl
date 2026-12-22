"""branch: switch to a workline, opening it from origin/main if new."""

from ... import git, refs

OPTS = set()
WORKLINE = "<w>"
ANY_BRANCH = True  # it moves to <w>
FETCH = ("fetch", "--quiet", "--no-auto-maintenance", "origin")


def run(opts):
    b = opts.branch
    if not b:
        print("branch needs a workline")
        return 1
    if not refs.NAME.fullmatch(b):
        print(f"{b} not a workline name")
        return 1
    if opts.remote and not git.has_branch(b):
        exists = git.on_origin(b)
        if exists is False:
            return 0
        if not exists or not git.do(*FETCH, b):
            print("fetch failed")
            return 1
    git.wipe(opts.bin)
    if not _switch(b, opts.remote):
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
        git.run(*FETCH, "main")
        if not git.ok(*FETCH, b):
            return git.do("switch", "--quiet", "--no-track", "-c", b, "origin/main")
    return git.do("switch", "--quiet", "-c", b, "--track", f"origin/{b}")
