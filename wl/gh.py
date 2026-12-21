"""GitHub CLI (gh) wrappers for wl."""

import json
import subprocess


def run(*args, env=None):
    """Run gh and return CompletedProcess."""
    return subprocess.run(
        ["gh", *args],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )


def prs(state, fields, *args):
    """List the repository's pull requests in state, leaving out those from forks. Returns None
    when gh failed."""
    fields += ",isCrossRepository"
    p = run("pr", "list", "--state", state, *args, "--json", fields, "-q", ".")
    if p.returncode != 0:
        return None
    try:
        found = json.loads(p.stdout.strip() or "[]")
    except ValueError:
        return None
    if not isinstance(found, list):
        return None
    return [pr for pr in found if not pr.get("isCrossRepository")]
