"""The version `wl --version` prints.

A package has VERSION beside this file. A checkout has none, so the string is
`git describe` of this directory: annotated tags only, the releases. A GIT_DIR
or GIT_WORK_TREE of the caller is dropped, so git reads this checkout.
"""

import os
import subprocess
from pathlib import Path


def read_version(directory):
    """The set version in that directory, or else `git describe` of it."""
    try:
        text = (Path(directory) / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        text = ""
    if text:
        return text
    got = subprocess.run(
        ["git", "-C", str(directory), "describe"],
        check=False,
        capture_output=True,
        text=True,
        env={k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")},
    )
    return got.stdout.strip() if got.returncode == 0 else ""
