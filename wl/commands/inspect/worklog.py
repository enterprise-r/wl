"""worklog: commits over origin/main."""

from ... import git, parse
from ...output import git_member, git_text, member

OPTS = {"--json"}
RANGE = "origin/main..HEAD"


def run(opts):
    b = git.head_branch()
    if not b or b == "main":
        if opts.json:
            member("branch", b)
            member("base", None)
            member("commits", [])
        else:
            print("-")
        return 0
    if not git.has_ref("origin/main"):
        if opts.json:
            member("branch", b)
            member("base", None)
            member("commits", [])
        else:
            print("no main")
        return 0
    base = git.stdout("merge-base", "origin/main", "HEAD")
    if not base:
        return 1
    if opts.json:
        member("branch", b)
        member("base", base)
        log = ("log", "-z", "--reverse", "--no-renames", "--name-only", parse.LOG_FORMAT)
        return git_member("commits", parse.full_commits, *log, RANGE)
    return git_text("log", "--reverse", "--format=%h %s", RANGE)
