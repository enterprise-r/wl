"""history: every commit of the repository, newest first."""

from ... import git, parse
from ...output import emit, git_json, git_text

OPTS = {"--json"}


def run(opts):
    if not git.has_ref("HEAD"):
        emit({"commits": []}) if opts.json else print("-")
        return 0
    if opts.json:
        return git_json(
            "commits", parse.history_commits, "log", "-z", "--name-only", parse.HISTORY_FORMAT
        )
    return git_text("log", "--format=%h %s")
