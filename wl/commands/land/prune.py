"""prune: list or delete branches that are landed or gone upstream."""

from ... import gh, git, workline
from ...output import done

OPTS = {"--apply", "--local", "--no-gh", "--upstream"}


def run(opts):
    if not opts.local and not workline.fetch():
        return 1
    merged = None
    if opts.gh:
        prs = gh.prs("merged", "headRefName,headRefOid", "--limit", "1000")
        if prs is None:
            print("gh failed")
            return 1
        merged = tips_by_branch(prs)

    on_origin = {} if opts.local else prunable_on_origin(merged)
    here, unmerged = prunable_here(on_origin, merged)
    if not on_origin and not here and not unmerged:
        print("-")
    ok = True
    for b, sha in on_origin.items():
        ok &= _delete_on_origin(b, sha, opts.apply)
    for b, sha in here.items():
        ok &= _delete_here(b, sha, opts.apply)
    for b in unmerged:
        print(f"kept {b} (unmerged)")
    return 0 if ok else 1


def tips_by_branch(prs):
    """{branch: tips} of pull requests."""
    tips = {}
    for pr in prs:
        tips.setdefault(pr["headRefName"], set()).add(pr["headRefOid"])
    return tips


def prunable_on_origin(merged):
    """{branch: sha} of branches on origin at the tip of a merged pull request, given merged as
    tips by branch, or landed by git alone when merged is None; never main or archive/."""
    refs = git.stdout(
        "for-each-ref", "--format=%(refname:lstrip=3) %(objectname)", "refs/remotes/origin"
    )
    found = {}
    for line in (refs or "").splitlines():
        b, sha = line.split()
        if b in ("main", "HEAD") or b.startswith("archive/"):
            continue
        if git.landed(sha) if merged is None else sha in merged.get(b, ()):
            found[b] = sha
    return found


def prunable_here(on_origin, merged):
    """(landed, unmerged): {branch: sha} of local branches that are landed, and those whose
    upstream is gone or among on_origin with commits not landed; never main, the current one,
    or one with no upstream."""
    current = git.head_branch()
    refs = git.stdout(
        "for-each-ref",
        "--format=%(refname:lstrip=2)\t%(objectname)\t%(upstream)\t%(upstream:track)",
        "refs/heads",
        strip=False,
    )
    landed, unmerged = {}, []
    for line in (refs or "").splitlines():
        b, sha, upstream, track = line.split("\t")
        if not upstream or b in ("main", current):
            continue
        upstream_name = upstream.removeprefix("refs/remotes/origin/")
        if git.landed(sha, (merged or {}).get(upstream_name, ())):
            landed[b] = sha
        elif track == "[gone]" or upstream_name in on_origin:
            unmerged.append(b)
    return landed, unmerged


def _delete_on_origin(b, sha, apply):
    tip = sha[:7]
    ok, refusal = git.unpush(b, sha) if apply else (True, "")
    if refusal:
        print(refusal)
    else:
        done(f"deleted origin/{b} at {tip}", apply)
    return ok


def _delete_here(b, sha, apply):
    if apply:
        if not workline.delete_branch(b, sha):
            return False
        git.drop_lease(b)
    done(f"deleted {b} at {sha[:7]}", apply)
    return True
