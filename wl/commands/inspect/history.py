"""history: every commit of the repository, newest first."""

from ... import git, parse
from ...output import git_member, git_text, member

OPTS = {"--json"}


def run(opts):
    if not git.has_ref("HEAD"):
        if opts.json:
            member("commits", [])
        else:
            print("-")
        return 0
    if opts.json:
        return git_member(
            "commits", parse.history_commits, "log", "-z", "--name-only", parse.HISTORY_FORMAT
        )
    return git_text("log", "--format=%h %s")
