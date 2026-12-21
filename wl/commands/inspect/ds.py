"""ds: diff stat against origin/main."""

from ... import git, parse
from ...output import git_member, git_text, na

OPTS = {"--json"}
RANGE = "origin/main...HEAD"


def run(opts):
    if not git.has_ref("origin/main"):
        na("files", "no main", opts.json)
        return 0
    if opts.json:
        return git_member(
            "files", parse.numstat, "diff", "--numstat", "-z", "--no-renames", RANGE
        )
    return git_text("-c", "color.diff=false", "diff", "--stat", RANGE)
