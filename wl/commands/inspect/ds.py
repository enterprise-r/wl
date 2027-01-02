"""ds: diff stat against origin/main."""

from ... import git, parse
from ...output import emit, git_json, git_text

OPTS = {"--worktree", "--json"}


def run(opts):
    if not git.has_ref(git.ORIGIN_MAIN):
        emit({"files": None}) if opts.json else print("no origin/main")
        return 0
    base = git.stdout("merge-base", git.ORIGIN_MAIN, "HEAD")
    if not base:
        print("no merge base")
        return 1
    target = base if opts.worktree else f"{base}..HEAD"
    if opts.json:
        return git_json(
            "files", parse.numstat, "diff", "--numstat", "-z", "--no-renames", target
        )
    return git_text("-c", "color.diff=false", "diff", "--stat", target)
