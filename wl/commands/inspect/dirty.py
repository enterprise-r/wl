"""dirty: short status of the working tree."""

from ... import parse
from ...output import git_json, git_text

OPTS = {"--json"}


def run(opts):
    if opts.json:
        return git_json(
            "files", parse.porcelain, "status", "--porcelain", "-z", "--untracked-files=all"
        )
    return git_text("-c", "color.status=false", "status", "-s", "--untracked-files=normal")
