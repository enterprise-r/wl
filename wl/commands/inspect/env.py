"""env: versions of wl and its tools, and set modes."""

import platform
import subprocess

from ... import git
from ...modes import Modes
from ...output import emit
from ...version import wl_version

OPTS = {"--env", "--json"}
NO_REPO = True  # reads only tools and environment, touching no repository or network
SHOWS_MODES = True  # so it refuses none of them


def run(opts):
    """With --env, the modes alone, as status --field gives one field."""
    tools = {} if opts.env_only else _tools()
    modes = Modes.read().set()
    if opts.json:
        emit({**tools, "env": modes})
        return 0
    for name, value in tools.items():
        print(f"{name} {value or '-'}")
    line = " ".join(f"{k}={v}" for k, v in modes.items()) or "-"
    print(line if opts.env_only else f"env {line}")
    return 0


def _tools():
    """The versions of wl and the tools it runs on, None where text prints -."""
    return {
        "wl": wl_version() or None,
        "python": platform.python_version(),
        "git": git.version(),
        "gh": _gh_version(),
    }


def _gh_version():
    """The version `gh --version` prints (`gh version <v> ...`), or None when gh is not found
    or fails: wl runs without it."""
    try:
        p = subprocess.run(["gh", "--version"], check=False, capture_output=True, text=True)
    except FileNotFoundError:
        return None
    return p.stdout.split()[2] if p.returncode == 0 else None
