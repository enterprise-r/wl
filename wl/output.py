"""Text and JSON output helpers for wl.

Those that run git to print what it says return an exit code, for a command to end on: git_text
and git_json 0, since a failure of git stops wl."""

import json
import subprocess

from . import git, parse


def emit(data):
    print(json.dumps(data, ensure_ascii=False))


def git_text(*args):
    """Run git and print its output, or - when it has none."""
    print(git.read(*args).rstrip("\n") or "-")
    return 0


def git_raw(*args):
    """Have git print to stdout itself, byte for byte."""
    return subprocess.run(["git", "--no-pager", *args], check=False).returncode


def git_json(key, parser, *args):
    """Run git and print `{key: parser(stdout)}` as JSON."""
    emit({key: parser(git.read(*args))})
    return 0


def log_commits(*log_args):
    """Commits of git log, oldest first."""
    return parse.commits(git.read("log", "--reverse", parse.COMMIT_FORMAT, *log_args))


def log_lines(*log_args):
    """Print what git log says, and nothing when it has no commits."""
    if out := git.read("log", *log_args).rstrip("\n"):
        print(out)


def replaced(remote, head):
    """List the commits a push of head replaces on origin at remote, then those it brings."""
    origin = git.read("log", "--format=origin %s", f"{head}..{remote}")
    return (origin + git.read("log", "--format=local %s", f"{remote}..{head}")).splitlines()


def done(text, applied):
    """Print what was done or, in the same words marked (dry-run), what --apply would do."""
    print(text if applied else f"{text} (dry-run)")


def plus_minus(rev_range):
    """Ahead/behind counts for rev_range as [ahead, -behind]."""
    ahead, behind = map(
        int, git.read("rev-list", "--left-right", "--count", rev_range).split()
    )
    return [ahead, -behind]


def format_plus_minus(counts):
    """Format [ahead, -behind] as '+a -b', or '' when both are zero."""
    ahead, behind = counts
    return " ".join(
        filter(None, (f"+{ahead}" if ahead else "", f"{behind}" if behind else ""))
    )
