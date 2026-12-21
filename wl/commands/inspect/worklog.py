"""worklog: commits over origin/main."""

from ... import git, parse
from ...output import git_member, git_text, member

OPTS = {"--json"}
RANGE = "origin/main..HEAD"


def run(opts):
    b = git.head_branch()
    if b == "main":
        if opts.json:
            member("branch", "main")
            member("commits", [])
        else:
            print("-")
        return 0
    if not git.has_ref("origin/main"):
        print("no main")
        return 0
    if opts.json:
        member("branch", b)
        log = ("log", "-z", "--reverse", "--no-renames", "--name-only", parse.LOG_FORMAT)
        return git_member("commits", parse.full_commits, *log, RANGE)
    return git_text("log", "--reverse", "--format=%h %s", RANGE)
