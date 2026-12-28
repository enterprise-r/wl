"""The version `wl --version` prints.

The string is `git describe` of this directory over its `v*` tags, the
releases: any other tag is no release. A GIT_DIR or GIT_WORK_TREE of the
caller is dropped, so git reads this checkout.
"""

import os
import subprocess
from pathlib import Path


def wl_version():
    """The version of this wl, empty when it has no `v*` tag."""
    return read_version(Path(__file__).resolve().parent)


def read_version(directory):
    """`git describe` of that directory, or empty when it has no `v*` tag."""
    got = subprocess.run(
        ["git", "-C", str(directory), "describe", "--tags", "--match", "v*"],
        check=False,
        capture_output=True,
        text=True,
        env={k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")},
    )
    return got.stdout.strip() if got.returncode == 0 else ""
