"""branches: list live branches with their latest pull request."""

from ... import gh, git, workline
from ...output import emit
from .prune import prunable_here, prunable_on_origin, tips_by_branch

OPTS = {"--no-gh", "--json", "--upstream"}


def run(opts):
    if not workline.fetch():
        return 1
    prs, merged = [], None
    if opts.gh:
        fields = "headRefName,headRefOid,state,number,isDraft"
        prs = gh.prs("all", fields, "--limit", "1000")
        if prs is None:
            print("gh failed")
            return 1
        merged = tips_by_branch(pr for pr in prs if pr["state"] == "MERGED")

    pruned = prunable_on_origin(merged)
    on_origin = _names("refs/remotes/origin", 3) - set(pruned)
    here = _names("refs/heads", 2) - set(prunable_here(pruned, merged)[0])
    items = []
    for name in sorted(here | on_origin):
        item = {"name": name, "local": name in here, "origin": name in on_origin}
        if opts.gh:
            item["pr"] = _latest_pr(name, prs)
        items.append(item)

    if opts.json:
        emit({"branches": items})
    else:
        print("\n".join(map(_line, items)) or "-")
    return 0


def _names(namespace, depth):
    """The branches under a ref namespace of that depth, but main and archive/."""
    refs = git.stdout("for-each-ref", f"--format=%(refname:lstrip={depth})", namespace) or ""
    return {
        name
        for name in refs.splitlines()
        if name not in ("main", "HEAD") and not name.startswith("archive/")
    }


def _latest_pr(name, prs):
    """The pull request of a branch, the first as gh lists the newest first, or None."""
    for pr in prs:
        if pr["headRefName"] == name:
            return {
                "number": pr["number"],
                "state": pr["state"],
                "draft": bool(pr.get("isDraft")),
            }
    return None


def _line(item):
    words = [item["name"]]
    if not item["origin"]:
        words.append("local")
    if "pr" in item:
        pr = item["pr"]
        words.append(f"{pr['state']} #{pr['number']}" if pr else "no PR")
        if pr and pr["draft"]:
            words.append("draft")
    return " ".join(words)
