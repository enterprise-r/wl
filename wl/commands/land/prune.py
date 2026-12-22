"""prune: list or delete branches that are landed or gone upstream."""

from ... import gh, git, workline
from ...output import done

OPTS = {"--apply", "--local", "--no-gh"}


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

    on_origin = [] if opts.local else prunable_on_origin(merged)
    here, unmerged = prunable_here(on_origin, merged)
    if not on_origin and not here and not unmerged:
        print("-")
    for b in on_origin:
        _delete_on_origin(b, opts.apply)
    for b in here:
        _delete_here(b, opts.apply)
    for b in unmerged:
        print(f"kept {b} (unmerged)")
    return 0


def tips_by_branch(prs):
    """{branch: tips} of pull requests."""
    tips = {}
    for pr in prs:
        tips.setdefault(pr["headRefName"], set()).add(pr["headRefOid"])
    return tips


def prunable_on_origin(merged):
    """The branches on origin at the tip of a merged pull request, given merged as tips by
    branch, or landed by git alone when merged is None; never main or archive/."""
    refs = git.stdout(
        "for-each-ref", "--format=%(refname:lstrip=3) %(objectname)", "refs/remotes/origin"
    )
    names = []
    for line in (refs or "").splitlines():
        b, sha = line.split()
        if b in ("main", "HEAD") or b.startswith("archive/"):
            continue
        if git.landed(sha) if merged is None else sha in merged.get(b, ()):
            names.append(b)
    return names


def prunable_here(on_origin, merged):
    """(landed, unmerged): the local branches that are landed, and those whose upstream is gone
    or among on_origin with commits not landed; never main, the current one, or one with no
    upstream."""
    current = git.head_branch()
    refs = git.stdout(
        "for-each-ref",
        "--format=%(refname:short)\t%(upstream)\t%(upstream:track)",
        "refs/heads",
        strip=False,
    )
    landed, unmerged = [], []
    for line in (refs or "").splitlines():
        b, upstream, track = line.split("\t")
        if not upstream or b in ("main", current):
            continue
        upstream_name = upstream.removeprefix("refs/remotes/origin/")
        if git.landed(b, (merged or {}).get(upstream_name, ())):
            landed.append(b)
        elif track == "[gone]" or upstream_name in on_origin:
            unmerged.append(b)
    return landed, unmerged


def _delete_on_origin(b, apply):
    tip = git.rev_parse(f"refs/remotes/origin/{b}", "--short")
    result, error = git.unpush(b) if apply else ("deleted", "")
    if result == "deleted":
        done(f"deleted origin/{b} at {tip}", apply)
    elif result == "protected":
        print(f"kept origin/{b} (protected)")
    else:
        print(f"origin/{b} not deleted: {error}")


def _delete_here(b, apply):
    tip = git.rev_parse(f"refs/heads/{b}", "--short")
    if apply:
        if not git.do("branch", "--quiet", "-D", b):
            return
        git.drop_lease(b)
    done(f"deleted {b} at {tip}", apply)
