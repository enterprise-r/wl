"""patch: diff from origin/main to the working tree."""

from ... import git
from ...output import git_member, git_text, member, na

OPTS = {"--prefix", "--json"}


def run(opts):
    b = git.head_branch()
    if not b or b == "main":
        return _no_patch("-", opts.json)
    if not git.has_ref("origin/main"):
        return _no_patch("no main", opts.json)
    base = git.stdout("merge-base", "origin/main", "HEAD")
    if not base:
        return 1

    directory = opts.prefix.rstrip("/")
    prefix = f"{directory}/" if directory not in ("", ".") else ""
    plain = ("--no-color", "--no-ext-diff", "--no-renames")
    prefixes = (f"--src-prefix=a/{prefix}", f"--dst-prefix=b/{prefix}")
    diff = ("-c", "core.quotepath=off", "diff", *plain, *prefixes, base)
    if opts.json:
        member("base", base)
        return git_member("patch", lambda patch: patch or None, *diff)
    return git_text(*diff)


def _no_patch(why, as_json):
    na("base", why, as_json)
    if as_json:
        member("patch", None)
    return 0
