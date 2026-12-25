"""The version `wl --version` prints.

The string is `git describe` of this directory: annotated tags only, the
releases. A GIT_DIR or GIT_WORK_TREE of the caller is dropped, so git reads
this checkout.
"""

import os
import subprocess


def read_version(directory):
    """`git describe` of that directory, or empty when it has no annotated tag."""
    got = subprocess.run(
        ["git", "-C", str(directory), "describe"],
        check=False,
        capture_output=True,
        text=True,
        env={k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")},
    )
    return got.stdout.strip() if got.returncode == 0 else ""
