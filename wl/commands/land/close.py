"""close: fast-forward main to the workline, then delete it."""

from ... import gh, git, workline
from ...output import done, log_lines

OPTS = {"--apply", "--no-merge", "--no-gh"}
WORKLINE = "[<w>]"


def run(opts):
    b, rc = workline.current()
    if rc is not None:
        return rc
    if not workline.fetch("origin"):
        return 1
    local = git.rev_parse(f"refs/heads/{b}")
    remote = git.rev_parse(f"refs/remotes/origin/{b}")
    tips = [sha for sha in (local, remote) if sha]
    if not tips:
        print("-")
        return 0

    if opts.no_merge:
        lands = False
    else:  # one landed in any way closes
        landed = _landed(b, tips, opts.gh)
        if landed is None:
            return 1
        lands = not landed
    acting = opts.apply or (not lands and not opts.no_merge)
    if acting:
        git.wipe(opts.bin)
        if not git.tracked_clean():
            print("dirty")
            return 1
    workline.warn_dirty()
    issues = None  # those to close, once landed here
    if lands:
        if len(set(tips)) > 1:
            print(f"{b} differs from origin/{b}")
            return 1
        issues = _land(b, tips[0], opts)
        if issues is None:
            return 1
    if not acting:
        _list_close(b, tips, issues or [], opts)
        return 0

    switched = git.do("switch", "--quiet", "main")
    if not switched or not git.do("merge", "--quiet", "--ff-only", "origin/main"):
        print("main blocked")
        return 1
    if issues is None:  # GitHub closes the pull request of a landing itself
        issues = _close_pr(b, "Abandoned" if opts.no_merge else "Landed on main", opts.gh)
    if not opts.no_merge:
        for issue in issues:
            _close_issue(issue)
    if remote:
        _delete_on_origin(b)
    if local:
        git.run("branch", "--quiet", "-D", b)
    git.drop_lease(b)
    print(f"{b} closed")
    return 0


def _list_close(b, tips, issues, opts):
    """Print what closing would, after the commits a discard loses."""
    if opts.no_merge:
        log_lines("--format=lost %h %s", *tips, "--not", "origin/main")
        n, _ = _open_pr(b, opts.gh)
        if n:
            done(f"#{n} closed", opts.apply)
    for issue in issues:
        done(f"{_short(issue)} closed", opts.apply)
    done(f"{b} closed", opts.apply)


def _land(b, sha, opts):
    """Fast-forward origin/main to sha. Returns the issues that closes, or None once said why
    it does not."""
    if not git.is_ancestor("origin/main", sha):
        print(f"{b} not on origin/main, rebase it")
        return None
    issues = _accepted_issues(b, sha) if opts.gh else _finished_issues(b, sha)
    if issues is None:
        return None
    if opts.apply:
        if not git.do("push", "--quiet", "origin", f"{sha}:main"):
            return None
        git.fetch("origin")
    done(f"{b} fast-forwarded", opts.apply)
    return issues


def _accepted_issues(b, sha):
    """The issues of an open pull request that may land at sha, or None once said why not."""
    fields = (
        "number,headRefOid,isDraft,latestReviews,"
        "statusCheckRollup,updatedAt,closingIssuesReferences"
    )
    prs = gh.prs("open", fields, "--head", b)
    if prs is None:
        print("gh failed")
        return None
    refusal = [f"{b} has no open pull request"]
    for pr in prs:
        refusal = _pr_refusal(pr, sha)
        if not refusal:
            return gh.closes_list(pr)
    print("\n".join(refusal))
    return None


def _pr_refusal(pr, sha):
    """The lines saying why a pull request may not land at sha, none when it may."""
    n = pr["number"]
    head = pr.get("headRefOid") or ""
    if head != sha:
        return [f"#{n} is at {head[:7]}, not {sha[:7]}"]
    lines = []
    if pr.get("isDraft"):
        lines.append(f"#{n} is a draft, ready it")
    if any(r.get("state") == "CHANGES_REQUESTED" for r in pr.get("latestReviews") or []):
        lines.append(f"#{n} has changes requested")
    checks = gh.check_words(gh.check_state(pr))
    if checks == "no checks" and _has_workflows(sha):
        lines.append(f"#{n} no checks, its workflows have not run")
    elif checks not in ("checks passed", "no checks"):
        lines.append(f"#{n} {checks}")
    return lines


def _has_workflows(sha):
    """True when the tree at sha has GitHub workflows."""
    return bool(git.stdout("ls-tree", "--full-tree", "--name-only", sha, ".github/workflows/"))


def _finished_issues(b, sha):
    """No issues, git alone knowing none, or None once said what ready or sign would still do."""
    if workline.has_unsigned(f"origin/main..{sha}"):
        print(f"{b} unsigned, sign it")
        return None
    if todo := workline.fixups() + workline.untagged():
        print("\n".join(todo))
        print(f"{b} not ready, run ready")
        return None
    return []


def _landed(b, tips, use_gh):
    """True when every tip of the workline is landed, or None once said gh failed."""
    merged = set()
    if use_gh:
        prs = gh.prs("merged", "headRefOid", "--head", b)
        if prs is None:
            print("gh failed")
            return None
        merged = {pr["headRefOid"] for pr in prs}
    return all(git.landed(sha, merged) for sha in tips)


def _close_pr(b, comment, use_gh):
    """Close the open pull request, if any. Returns the issues it closes."""
    n, issues = _open_pr(b, use_gh)
    if n:
        p = gh.run("pr", "close", n, "--comment", comment)
        print(f"#{n} closed" if p.returncode == 0 else f"#{n} not closed")
    return issues


def _open_pr(b, use_gh):
    """(number, [owner/repo#n, ...]) of the open pull request, the issues it closes, or ("", [])
    when there is none or gh is not used."""
    pr = gh.open_pr(b, "number,closingIssuesReferences") if use_gh else None
    return (str(pr["number"]), gh.closes_list(pr)) if pr else ("", [])


def _close_issue(issue):
    """Close an issue, given as owner/repo#n, as completed."""
    repo, _, n = issue.rpartition("#")
    p = gh.run("issue", "close", n, "--repo", repo, "--reason", "completed")
    name = _short(issue)
    print(f"{name} closed" if p.returncode == 0 else f"{name} not closed")


def _short(issue):
    """repo#n of owner/repo#n."""
    return issue.split("/", 1)[-1]


def _delete_on_origin(b):
    result, error = git.unpush(b)
    if result == "protected":
        print(f"kept origin/{b} (protected)")
    elif result == "failed":
        print(f"origin/{b} not deleted: {error}")
    git.fetch("origin")
