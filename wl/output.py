"""Text and JSON-member output helpers for wl.

Those that run git to print what it says return an exit code, for a command to end on."""

import json

from . import git, parse


def member(key, value):
    """Print one JSON member line: `"key": value`."""
    print(f'"{key}": {json.dumps(value, ensure_ascii=False)}')


def na(key, text, as_json):
    """Print text or JSON null for an absent field."""
    if as_json:
        member(key, None)
    else:
        print(text)


def git_text(*args):
    """Run git and print its output, or - when it has none."""
    p = git.run(*args)
    if p.returncode != 0:
        return 1
    print(p.stdout.rstrip("\n") or "-")
    return 0


def git_member(key, parser, *args):
    """Run git and print its output, through parser, as a JSON member."""
    p = git.run(*args)
    if p.returncode != 0:
        return 1
    member(key, parser(p.stdout))
    return 0


def log_member(key, *log_args):
    """Print the commits of git log, oldest first, as a JSON member [{sha, subject}]."""
    return git_member(key, parse.commits, "log", "--reverse", "--format=%h %s", *log_args)


def log_lines(*log_args):
    """Print what git log says, and nothing when it has no commits."""
    if out := git.stdout("log", *log_args):
        print(out)


def done(text, applied):
    """Print what was done or, in the same words marked (dry-run), what --apply would do."""
    print(text if applied else f"{text} (dry-run)")


def plus_minus(field, rev_range, as_json):
    """Print ahead/behind counts for rev_range (+a -b or [a, -b]). Returns False when it does
    not resolve."""
    out = git.stdout("rev-list", "--left-right", "--count", rev_range)
    if out is None:
        return False
    ahead, behind = map(int, out.split())
    if as_json:
        member(field, [ahead, -behind])
    elif ahead or behind:
        counts = (f"+{ahead}" if ahead else "", f"-{behind}" if behind else "")
        print(" ".join(filter(None, counts)))
    return True
