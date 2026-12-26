"""ds: diff stat against origin/main."""

from ... import git, parse
from ...output import emit, git_json, git_text

OPTS = {"--worktree", "--json"}
RANGE = f"{git.ORIGIN_MAIN}...HEAD"


def run(opts):
    if not git.has_ref(git.ORIGIN_MAIN):
        emit({"files": None}) if opts.json else print("no origin/main")
        return 0
    target = git.stdout("merge-base", git.ORIGIN_MAIN, "HEAD") if opts.worktree else RANGE
    if not target:
        print("no merge base")
        return 1
    if opts.json:
        return git_json(
            "files", parse.numstat, "diff", "--numstat", "-z", "--no-renames", target
        )
    return git_text("-c", "color.diff=false", "diff", "--stat", target)
