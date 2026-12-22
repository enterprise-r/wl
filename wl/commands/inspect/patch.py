"""patch: diff from origin/main to the working tree."""

from ... import git
from ...output import emit, git_text

OPTS = {"--prefix", "--json"}


def run(opts):
    b = git.head_branch()
    if not b or b == "main":
        return _no_patch("-", opts.json)
    if not git.has_ref("origin/main"):
        return _no_patch("no main", opts.json)
    base = git.stdout("merge-base", "origin/main", "HEAD")
    if not base:
        print("no merge base")
        return 1

    directory = opts.prefix.rstrip("/")
    prefix = f"{directory}/" if directory not in ("", ".") else ""
    plain = ("--no-color", "--no-ext-diff", "--no-renames")
    prefixes = (f"--src-prefix=a/{prefix}", f"--dst-prefix=b/{prefix}")
    diff = ("-c", "core.quotepath=off", "diff", *plain, *prefixes, base)
    if opts.json:
        p = git.run(*diff)
        if p.returncode != 0:
            return 1
        emit({"base": base, "patch": p.stdout or None})
        return 0
    return git_text(*diff)


def _no_patch(why, as_json):
    emit({"base": None, "patch": None}) if as_json else print(why)
    return 0
