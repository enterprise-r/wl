"""Text and JSON output helpers for wl.

Those that run git to print what it says return an exit code, for a command to end on."""

import json
import subprocess

from . import git, parse


def emit(data):
    print(json.dumps(data, ensure_ascii=False))


def git_read(parser, *args):
    """Run git and parse its stdout, or return None on failure."""
    p = git.run(*args)
    return parser(p.stdout) if p.returncode == 0 else None


def git_text(*args):
    """Run git and print its output, or - when it has none."""
    p = git.run(*args)
    if p.returncode != 0:  # pragma: no cover
        return 1
    print(p.stdout.rstrip("\n") or "-")
    return 0


def git_raw(*args):
    """Have git print to stdout itself, byte for byte."""
    return subprocess.run(["git", "--no-pager", *args], check=False).returncode


def git_json(key, parser, *args):
    """Run git and print `{key: parser(stdout)}` as JSON."""
    val = git_read(parser, *args)
    if val is None:  # pragma: no cover
        return 1
    emit({key: val})
    return 0


def log_commits(*log_args):
    """Commits of git log, oldest first, or None on failure."""
    return git_read(parse.commits, "log", "--reverse", parse.COMMIT_FORMAT, *log_args)


def log_lines(*log_args):
    """Print what git log says, and nothing when it has no commits."""
    if out := git.stdout("log", *log_args):
        print(out)


def log_replaced(remote, head):
    """List the commits a push of head replaces on origin at remote, then those it brings."""
    log_lines("--format=origin %s", f"{head}..{remote}")
    log_lines("--format=local %s", f"{remote}..{head}")


def done(text, applied):
    """Print what was done or, in the same words marked (dry-run), what --apply would do."""
    print(text if applied else f"{text} (dry-run)")


def plus_minus(rev_range):
    """Ahead/behind counts for rev_range as [ahead, -behind], or None if unresolved."""
    out = git.stdout("rev-list", "--left-right", "--count", rev_range)
    if out is None:
        return None
    ahead, behind = map(int, out.split())
    return [ahead, -behind]


def format_plus_minus(counts):
    """Format [ahead, -behind] as '+a -b', or '' when both are zero."""
    ahead, behind = counts
    return " ".join(
        filter(None, (f"+{ahead}" if ahead else "", f"{behind}" if behind else ""))
    )
