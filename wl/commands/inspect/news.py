"""news: commits on main since local midnight."""

from ... import git
from ...output import git_text, log_member, member

OPTS = {"--json"}
ANY_BRANCH = True  # it reads main, whatever is checked out


def run(opts):
    if not git.has_ref("main"):
        print("no main")
        return 0
    if opts.json:
        member("branch", "main")
        return log_member("commits", "--since=midnight", "main")
    return git_text("log", "--reverse", "--format=%h %s", "--since=midnight", "main")
