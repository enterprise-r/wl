"""patch: diff from origin/main to the working tree."""

import sys

from ... import git
from ...output import emit, git_raw

OPTS = {"--prefix", "--json"}


def run(opts):
    b = git.head_branch()
    if not b or b == "main":
        if opts.json:
            emit({"base": None, "patch": None})
        return 0
    if not git.has_ref(git.ORIGIN_MAIN):
        return _fail(opts, "no origin/main")
    base = git.stdout("merge-base", git.ORIGIN_MAIN, "HEAD")
    if not base:
        return _fail(opts, "no merge base")

    directory = opts.prefix.rstrip("/")
    prefix = f"{directory}/" if directory not in ("", ".") else ""
    plain = ("--no-color", "--no-ext-diff", "--no-renames")
    prefixes = (f"--src-prefix=a/{prefix}", f"--dst-prefix=b/{prefix}")
    diff = ("-c", "core.quotepath=off", "diff", *plain, *prefixes, base)
    if opts.json:
        p = git.run(*diff)  # no git.read: _fail also names the checkout
        if p.returncode != 0:
            return _fail(opts, "diff failed")
        emit({"base": base, "patch": p.stdout or None})
        return 0
    if git_raw(*diff):
        return _fail(opts, "diff failed")
    return 0


def _fail(opts, why):
    """Say why on stderr, stdout being the patch, naming the checkout by --prefix: the raw
    theme prints none."""
    print(f"{opts.prefix}: {why}" if opts.prefix else why, file=sys.stderr)
    return 1
