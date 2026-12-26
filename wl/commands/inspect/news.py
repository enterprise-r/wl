"""news: commits on main since local midnight."""

from ... import git
from ...output import emit, git_text, log_commits

OPTS = {"--json"}
ANY_BRANCH = True  # it reads main, whatever is checked out


def run(opts):
    if not git.has_branch("main"):
        print("no main")
        return 0
    main = git.head_ref("main")
    if opts.json:
        commits = log_commits("--since=midnight", main)
        if commits is None:  # pragma: no cover
            return 1
        emit({"branch": "main", "commits": commits})
        return 0
    return git_text("log", "--reverse", "--format=%h %s", "--since=midnight", main)
