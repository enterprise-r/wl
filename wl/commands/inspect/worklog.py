"""worklog: commits over origin/main."""

from ... import git, parse
from ...output import emit, git_read, git_text

OPTS = {"--json"}
RANGE = f"{git.ORIGIN_MAIN}..HEAD"


def run(opts):
    b = git.head_branch()
    if b == "main":
        emit({"branch": b, "base": None, "commits": []}) if opts.json else print("-")
        return 0
    if not git.has_ref(git.ORIGIN_MAIN):
        emit({"branch": b, "base": None, "commits": []}) if opts.json else print(
            "no origin/main"
        )
        return 0
    base = git.stdout("merge-base", git.ORIGIN_MAIN, "HEAD")
    if not base:
        print("no merge base")
        return 1
    if opts.json:
        log = ("log", "-z", "--reverse", "--no-renames", "--name-only", parse.LOG_FORMAT)
        commits = git_read(parse.full_commits, *log, RANGE)
        if commits is None:  # pragma: no cover
            return 1
        emit({"branch": b, "base": base if b else None, "commits": commits})
        return 0
    return git_text("log", "--reverse", "--format=%h %s", RANGE)
