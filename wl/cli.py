"""CLI argument parsing, environment mode resolution, and dispatch for wl."""

import os
import sys
from dataclasses import dataclass

from . import git, refs, usage
from .commands import COMMANDS

HELP = {"-h", "--help"}

# option: (attribute of Options, value it sets)
BOOL_FLAGS = {
    "--local": ("local", True),
    "--no-gh": ("gh", False),
    "--json": ("json", True),
}

# option: (attribute of Options, values it takes, any when None)
VALUE_FLAGS = {
    "--prefix": ("prefix", None),
    "--field": ("field", ("branch", "dirty", "line", "main", "pr")),
}


@dataclass
class Options:
    """What a command is asked to do. Those with no option come from the environment alone."""

    # Any command
    branch: str = ""
    gh: bool = True
    local: bool = False
    json: bool = False
    # status, patch
    field: str = ""
    prefix: str = ""


class UsageError(Exception):
    """A command line wl cannot run: it says why and exits 2."""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv:
        print(usage.overview(), file=sys.stderr)
        return 2
    try:
        return _dispatch(argv[0], argv[1:])
    except UsageError as e:
        print(f"wl: {e}", file=sys.stderr)
        return 2


def _dispatch(cmd, args):
    if cmd == "help" or cmd in HELP:
        return _help(args[0] if args else None)
    if HELP & set(args):
        return _help(cmd)
    if cmd == "commit-msg":
        if len(args) != 1:
            raise UsageError("commit-msg requires a file")
        return refs.commit_msg(args[0])
    if cmd not in COMMANDS:
        raise UsageError(f"unknown command {cmd}, see wl --help")

    handler = COMMANDS[cmd]
    opts = _options(cmd, handler, args)

    top = git.stdout("rev-parse", "--show-toplevel")
    if not top:
        print("not in a git checkout")
        return 1
    os.chdir(top)

    anywhere = not opts.branch or hasattr(handler, "ANY_BRANCH")
    if not anywhere and git.head_branch() != opts.branch:
        if not opts.json:
            print("-")
        return 0
    return handler.run(opts)


def _help(cmd):
    if cmd in (None, "commit-msg"):
        print(usage.overview())
    elif cmd in COMMANDS:
        print(usage.command(cmd))
    else:
        raise UsageError(f"unknown command {cmd}, see wl --help")
    return 0


def _options(cmd, handler, args):
    """The Options of a command line and the environment, the command line first."""
    opts = Options()
    _apply_args(cmd, handler, args, opts)
    _apply_env(cmd, handler.OPTS, opts)
    if opts.local:
        opts.gh = False
    return opts


def _apply_args(cmd, handler, args, opts):
    args = iter(args)
    for arg in args:
        if arg not in handler.OPTS:
            raise UsageError(f"unexpected {arg}, see wl {cmd} --help")
        if arg in BOOL_FLAGS:
            setattr(opts, *BOOL_FLAGS[arg])
        else:
            value = next(args, None)
            if value is None:
                raise UsageError(f"{arg} needs a value")
            _set_value(opts, arg, value)


def _set_value(opts, option, value):
    attr, choices = VALUE_FLAGS[option]
    if choices and value not in choices:
        raise UsageError(f"unknown field {value}")
    setattr(opts, attr, value)


def _apply_env(cmd, allowed, opts):
    env = os.environ
    if env.get("GH") == "0":
        opts.gh = False
    for mode, option in (("JSON", "--json"), ("LOCAL", "--local")):
        if env.get(mode) == "1":
            if option not in allowed:
                raise UsageError(f"{cmd} takes no {mode}=1, see wl {cmd} --help")
            setattr(opts, *BOOL_FLAGS[option])
    opts.branch = env.get("BRANCH", "")
