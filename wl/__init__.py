"""wl: workline life cycle on git and GitHub.

All submodules and command subpackages are imported eagerly so wl can safely switch, reset, or
rebase its own checkout.
"""

from . import cli, commands, gh, git, output, parse, refs, usage, version, workline

__all__ = [
    "cli",
    "commands",
    "gh",
    "git",
    "output",
    "parse",
    "refs",
    "usage",
    "version",
    "workline",
]
