"""branch: switch to a workline, opening it from origin/main if new."""

from ... import git, refs, workline

OPTS = {"--remote"}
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
    if not git.has_branch(b) and (opts.remote or not git.has_ref(git.remote_ref(b))):
        there = git.on_origin(b)
        if opts.remote and there is False:
            return 0
        if there is None:
            if opts.remote:
                print("fetch failed")
                return 1
            # Offline, b opens from what was last fetched.
        elif not workline.fetch("origin", "main", *([b] if there else [])):
            return 1
    args = _target(b)
    if not args:
        print("no origin/main")
        return 1
    git.wipe(opts.bin)
    if not git.do("switch", "--quiet", *args):
        print(f"{b} blocked")
        return 1
    if b != "main":
        git.save_lease(b)
    print(git.head_branch() or "")
    return 0


def _target(b):
    """Switch args for b: the local branch, else origin's, else a new one from origin/main.
    None when origin/main is absent."""
    if git.has_branch(b):
        return [b]
    remote_ref = git.remote_ref(b)
    if git.has_ref(remote_ref):
        return ["-c", b, "--track", remote_ref]
    if not git.has_ref(git.ORIGIN_MAIN):
        return None
    return ["--no-track", "-c", b, git.ORIGIN_MAIN]
