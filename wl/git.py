"""Git operations for wl: running git, and refs."""

import subprocess

# Running git


def run(*args, stderr=None):
    """Run a git command and return CompletedProcess, letting its errors through."""
    return subprocess.run(
        ["git", *args], check=False, stdout=subprocess.PIPE, stderr=stderr, text=True
    )


def stdout(*args, strip=True):
    """Return stdout of git command if it succeeds, else None. Its errors are dropped."""
    p = run(*args, stderr=subprocess.DEVNULL)
    if p.returncode != 0:
        return None
    return p.stdout.strip() if strip else p.stdout


def ok(*args):
    """Ask git a question: True if it exits 0. Its errors are dropped."""
    return run(*args, stderr=subprocess.DEVNULL).returncode == 0


def do(*args):
    """Have git act: True if it exits 0, else its errors are on stderr."""
    return run(*args).returncode == 0


def fetch(*args):
    """Fetch with prune, quiet, and no auto-maintenance. Returns True on success."""
    return do("fetch", "--prune", "--quiet", "--no-auto-maintenance", *args)


# Refs and history


def head_branch():
    """Return current branch short name, or None if detached."""
    return stdout("symbolic-ref", "--quiet", "--short", "HEAD")


def has_ref(ref):
    """Return True if ref resolves."""
    return ok("rev-parse", "--verify", "--quiet", ref)


def rev_parse(ref, *extra):
    """Resolve ref via rev-parse --verify --quiet, or None."""
    return stdout("rev-parse", "--verify", "--quiet", *extra, ref)
