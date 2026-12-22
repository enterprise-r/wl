"""ds: diff stat against origin/main."""

from ... import git, parse
from ...output import git_member, git_text, na

OPTS = {"--worktree", "--json"}
RANGE = "origin/main...HEAD"


def run(opts):
    if not git.has_ref("origin/main"):
        na("files", "no main", opts.json)
        return 0
    target = git.stdout("merge-base", "origin/main", "HEAD") if opts.worktree else RANGE
    if not target:
        return 1
    if opts.json:
        return git_member(
            "files", parse.numstat, "diff", "--numstat", "-z", "--no-renames", target
        )
    return git_text("-c", "color.diff=false", "diff", "--stat", target)
