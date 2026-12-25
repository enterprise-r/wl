"""graft: open a workline at a pull request's merge-base and push its head."""

import json

from ... import gh, git, refs, workline
from ...output import done

OPTS = {"--apply"}
PULL = "<n>"
WORKLINE = "<w>"
ANY_BRANCH = True  # it moves to <w>
MAINTAINER = True  # it refuses UPSTREAM=1


def run(opts):
    n, b = opts.pull, opts.branch
    if not n.isdigit() or not b:
        print("graft needs a pull request number and a workline")
        return 1
    if not refs.NAME.fullmatch(b) or b == "main":
        print(f"{b} not a workline name")
        return 1
    if not opts.gh:
        print("graft needs gh, drop GH=0")
        return 1
    if not workline.fetch("origin"):
        return 1
    if git.has_branch(b) or git.rev_parse(f"refs/remotes/origin/{b}"):
        print(f"{b} exists")
        return 1
    head, refusal = _pull(n)
    if refusal:
        print(refusal)
        return 1
    if not workline.fetch("origin", f"refs/pull/{n}/head"):
        return 1
    if git.rev_parse("FETCH_HEAD") != head:
        print(f"#{n} moved since gh read it")
        return 1
    base = git.stdout("merge-base", "refs/remotes/origin/main", head)
    if not base:
        print(f"#{n} shares no history with main")
        return 1
    if not opts.apply:
        done(f"{b} opened on origin at {base[:7]}", False)
        done(f"#{n} at {head[:7]} merged into {b}", False)
        return 0

    git.wipe(opts.bin)
    if not git.tracked_clean():
        print("dirty")
        return 1
    if not git.do("push", "--quiet", "origin", f"{base}:refs/heads/{b}"):
        print(f"{b} not opened on origin")
        return 1
    print(f"{b} opened on origin at {base[:7]}")
    if gh.hushed("pr", "edit", n, "--base", b).returncode != 0:
        print(f"#{n} not retargeted, {b} left on origin")
        return 1
    if not git.do("push", "--quiet", "origin", f"{head}:refs/heads/{b}"):
        print(f"#{n} not merged, left retargeted onto {b}")
        return 1
    p = gh.hushed("pr", "view", n, "--json", "headRefOid")
    if p.returncode != 0 or json.loads(p.stdout)["headRefOid"] != head:
        print(f"#{n} not at {head[:7]}, left retargeted onto {b}")
        return 1
    print(f"#{n} at {head[:7]} merged into {b}")
    if not workline.fetch("origin", b):  # pragma: no cover
        return 1
    if not git.do("switch", "--quiet", "-c", b, "--track", f"origin/{b}"):
        print(f"{b} blocked")
        return 1
    git.save_lease(b)
    if base != git.rev_parse("refs/remotes/origin/main"):
        print(f"{b} not on origin/main, rebase it")
    return 0


def _pull(n):
    """Pull request n's head commit, and why it cannot be grafted or None when it can."""
    p = gh.hushed("pr", "view", n, "--json", "state,isDraft,baseRefName,headRefOid")
    if p.returncode != 0:
        return "", "gh failed"
    pr = json.loads(p.stdout)
    if pr["state"] != "OPEN":
        return "", f"#{n} not open"
    if pr["isDraft"]:
        return "", f"#{n} is a draft"
    if pr["baseRefName"] != "main":
        return "", f"#{n} not based on main"
    return pr["headRefOid"], None
