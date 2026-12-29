"""CLI argument parsing, environment mode resolution, and dispatch for wl."""

import itertools
import os
import sys
from dataclasses import dataclass

from . import completion, gh, git, refs, usage
from .commands import COMMANDS, READ_ONLY
from .modes import Modes
from .version import wl_version

HELP = {"-h", "--help"}

BOOL_FLAGS = {
    "--apply": ("apply", True),
    "--local": ("local", True),
    "--replace-closes": ("replace_closes", True),
    "--draft": ("draft", True),
    "--upstream": ("upstream", True),
    "--no-merge": ("no_merge", True),
    "--review": ("review", True),
    "--no-gh": ("gh", False),
    "--wait": ("wait", True),
    "--individual": ("individual", True),
    "--worktree": ("worktree", True),
    "--env": ("env_only", True),
    "--json": ("json", True),
}

# option: (attribute of Options, values it takes, any when None)
VALUE_FLAGS = {
    "--closes": ("closes", None),
    "--prefix": ("prefix", None),
    "--tip": ("tip", None),
    "--onto": ("onto", ("main", "branch")),
    "--field": ("field", ("branch", "dirty", "line", "main", "pr")),
}


@dataclass
class Options:
    """What a command is asked to do. Those with no option come from the environment alone."""

    # Any command
    branch: str = ""
    apply: bool = False
    gh: bool = True
    local: bool = False
    json: bool = False
    bin: bool = False
    upstream: bool = False
    # branch
    remote: bool = False
    # graft
    pull: str = ""
    # fixup, amend, squash
    target: str = ""
    # rebase
    onto: str = "main"
    # pr, ready
    closes: tuple = ()
    replace_closes: bool = False
    draft: bool = False
    user: str = ""
    # ready
    individual: bool = False
    # checks
    wait: bool = False
    # close
    no_merge: bool = False
    review: bool = False
    # status, ds, patch, treeat
    field: str = ""
    worktree: bool = False
    prefix: str = ""
    tip: str = ""
    # env
    env_only: bool = False


class UsageError(Exception):
    """A command line wl cannot run: it says why and exits 2."""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        while argv[:1] == ["-C"]:
            if len(argv) < 2 or not argv[1]:
                raise UsageError("-C needs a path")
            path, argv = argv[1], argv[2:]
            try:
                os.chdir(path)
            except OSError as e:
                print(f"wl: cannot change to {path}: {e.strerror}", file=sys.stderr)
                return 1
        if not argv:
            print(usage.overview(), file=sys.stderr)
            return 2
        return _dispatch(argv[0], argv[1:])
    except UsageError as e:
        print(f"wl: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


def _dispatch(cmd, args):
    if cmd == "--version":
        if args:
            raise UsageError("--version takes no arguments")
        text = wl_version()
        print(f"wl {text}" if text else "wl")
        return 0
    if cmd == "help" or cmd in HELP:
        return _help(args[0] if args else None)
    if HELP & set(_flags(cmd, args)):
        return _help(cmd)
    if cmd == "commit-msg":
        if len(args) != 1:
            raise UsageError("commit-msg requires a file")
        return refs.commit_msg(args[0])
    if cmd == "completion":
        if len(args) != 1:
            raise UsageError("completion requires a shell (bash)")
        if args[0] != "bash":
            raise UsageError(f"unknown shell {args[0]}, expected bash")
        print(completion.bash(VALUE_FLAGS, HELP))
        return 0
    if cmd not in COMMANDS:
        raise UsageError(f"unknown command {cmd}, see wl --help")

    handler = COMMANDS[cmd]
    opts = _options(cmd, handler, args)
    if hasattr(handler, "NO_REPO"):
        return handler.run(opts)

    top = git.stdout("rev-parse", "--show-toplevel")
    if not top:
        print("not in a git checkout")
        return 1
    os.chdir(top)

    anywhere = not opts.branch or hasattr(handler, "ANY_BRANCH")
    if not anywhere and (git.head_branch() or git.rebase_branch()) != opts.branch:
        return 0
    if cmd not in READ_ONLY:
        if git.too_old():
            raise UsageError("needs git 2.45 or newer")
        if git.rebasing():
            print("rebase in progress, finish or abort it")
            return 1
    if opts.upstream and opts.gh:
        fork = gh.fork_of()
        if not fork:
            print("gh failed" if fork is None else "origin not a fork, drop UPSTREAM=1")
            return 1
        gh.FORK = fork
    if cmd in READ_ONLY or hasattr(handler, "OWN_SLOT"):
        return handler.run(opts)
    names = ["main" if git.head_branch() == "main" else refs.workline()]
    if hasattr(handler, "ANY_BRANCH"):
        names += ["main", opts.branch]
    watched = dict.fromkeys(n for n in names if n and (n == "main" or refs.NAME.fullmatch(n)))
    before = {n: git.refs_of(n) for n in watched}
    try:
        return handler.run(opts)
    finally:
        for n, refs_before in before.items():
            git.save_slot(n, cmd, *refs_before, err=opts.json)


def _help(cmd):
    if cmd in (None, "commit-msg"):
        print(usage.overview())
    elif cmd == "completion":
        print(usage.completion())
    elif cmd in COMMANDS:
        print(usage.command(cmd))
    else:
        raise UsageError(f"unknown command {cmd}, see wl --help")
    return 0


def _flags(cmd, args):
    """The arguments read as options: of a command with a target, those before it, as the
    target and any words after it end the line."""
    if hasattr(COMMANDS.get(cmd), "TARGET"):
        return list(itertools.takewhile(lambda arg: arg.startswith("-"), args))
    return args


def _options(cmd, handler, args):
    """The Options of a command line and the environment, the command line first."""
    opts = Options()
    flags = _flags(cmd, args)
    opts.target = " ".join(args[len(flags) :])
    given = _apply_args(cmd, handler, flags, opts)
    _apply_env(cmd, handler, given, opts)
    if opts.local:
        opts.gh = False
    return opts


def _apply_args(cmd, handler, args, opts):
    """Set opts from the command line. Returns the options given."""
    given = set()
    args = iter(args)
    for arg in args:
        if not arg.startswith("-") and not opts.pull and hasattr(handler, "PULL"):
            opts.pull = arg
            continue
        if not arg.startswith("-") and not opts.branch and hasattr(handler, "WORKLINE"):
            opts.branch = arg
            continue
        if arg not in handler.OPTS:
            raise UsageError(f"unexpected {arg}, see wl {cmd} --help")
        given.add(arg)
        if arg in BOOL_FLAGS:
            setattr(opts, *BOOL_FLAGS[arg])
        else:
            value = next(args, None)
            if value is None:
                raise UsageError(f"{arg} needs a value")
            _set_value(opts, arg, value)
    return given


def _set_value(opts, option, value):
    attr, choices = VALUE_FLAGS[option]
    if choices and value not in choices:
        raise UsageError(
            "--onto takes main or branch" if option == "--onto" else f"unknown field {value}"
        )
    if option == "--closes":
        value = tuple(value.replace(",", " ").split())
    setattr(opts, attr, value)


def _apply_env(cmd, handler, given, opts):
    """Set opts from the environment, where the command line did not. UPSTREAM=1 is for the
    commands that take --upstream; one of a maintainer refuses it, any other leaves it."""
    modes, allowed = Modes.read(), handler.OPTS
    if modes.apply == "1":
        opts.apply = True
    if modes.gh == "0":
        opts.gh = False
    if modes.bin == "1":
        opts.bin = True
    for mode, value, option in (
        ("JSON", modes.json, "--json"),
        ("LOCAL", modes.local, "--local"),
    ):
        if value == "1":
            if option not in allowed:
                if hasattr(handler, "SHOWS_MODES"):
                    continue
                raise UsageError(f"{cmd} takes no {mode}=1, see wl {cmd} --help")
            setattr(opts, *BOOL_FLAGS[option])
    if not opts.branch:
        opts.branch = modes.branch
    if modes.upstream == "1":
        if hasattr(handler, "MAINTAINER"):
            raise UsageError(f"{cmd} is for a maintainer, drop UPSTREAM=1")
        opts.upstream = "--upstream" in allowed

    if cmd == "branch" and modes.remote == "1":
        opts.remote = True
    if cmd == "rebase" and "--onto" not in given and modes.onto:
        _set_value(opts, "--onto", modes.onto)
    if cmd == "close" and modes.merge == "0":
        opts.no_merge = True
    if cmd == "close" and modes.review == "1":
        opts.review = True
    if cmd == "ready" and modes.individual == "1" and opts.gh and not opts.local:
        opts.individual = True
    if cmd == "checks":
        # APPLY=1 waits too, unless WAIT says otherwise.
        opts.wait = opts.wait or (modes.wait or modes.apply) == "1"
    if cmd in ("pr", "ready"):
        opts.user = modes.gh_pr_user
    if cmd == "pr":
        if modes.all == "1":
            opts.replace_closes = True
        if "--draft" not in given:
            opts.draft = modes.draft == "1"
