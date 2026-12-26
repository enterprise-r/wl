"""close: fast-forward main to the workline, then delete it."""

from ... import gh, git, workline
from ...output import done, log_lines

OPTS = {"--apply", "--no-merge", "--no-gh"}
MAINTAINER = True  # it refuses UPSTREAM=1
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
    else:  # landed in any way: only close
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
        return _list_close(b, tips, issues or [], opts)

    n = ""
    if issues is None:  # GitHub closes the pull request of a landing itself
        found = _open_pr(b, opts.gh)
        if found is None:
            return 1
        n, issues = found
    switched = git.do("switch", "--quiet", "main")
    if not switched or not git.fast_forward("origin/main"):
        print("main blocked")
        return 1
    ok = True
    if n:
        ok &= _close_pr(n, "Abandoned" if opts.no_merge else "Landed on main")
    if not opts.no_merge:
        for issue in issues:
            ok &= _close_issue(issue)
    if remote:
        ok &= _delete_on_origin(b)
    if local:
        git.run("branch", "--quiet", "-D", b)
    git.drop_lease(b)
    print(f"{b} discarded" if opts.no_merge else f"{b} closed")
    return 0 if ok else 1


def _list_close(b, tips, issues, opts):
    """Print what closing would, after the commits a discard loses. Returns the exit code."""
    if opts.no_merge:
        log_lines("--format=discarded %h %s", *tips, "--not", "origin/main")
        found = _open_pr(b, opts.gh)
        if found is None:
            return 1
        if found[0]:
            done(f"#{found[0]} closed", opts.apply)
    for issue in issues:
        done(f"{_short(issue)} closed", opts.apply)
    done(f"{b} discarded" if opts.no_merge else f"{b} closed", opts.apply)
    return 0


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
        if not workline.push(f"{sha}:main"):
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
    if checks == "no checks" and git.has_workflows(sha):
        lines.append(f"#{n} no checks, its workflows have not run")
    elif checks not in ("checks passed", "no checks"):
        lines.append(f"#{n} {checks}")
    return lines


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


def _close_pr(n, comment):
    """Close pull request n with comment. Returns True on success."""
    p = gh.run("pr", "close", n, "--comment", comment)
    print(f"#{n} closed" if p.returncode == 0 else f"#{n} not closed")
    return p.returncode == 0


def _open_pr(b, use_gh):
    """(number, [owner/repo#n, ...]) of the open pull request, ("", []) when there is none or
    gh is not used, or None once said gh failed."""
    if not use_gh:
        return "", []
    pr = gh.open_pr(b, "number,closingIssuesReferences")
    if pr is None:
        print("gh failed")
        return None
    return (str(pr["number"]), gh.closes_list(pr)) if pr else ("", [])


def _close_issue(issue):
    """Close an issue, given as owner/repo#n, as completed. Returns True on success."""
    repo, _, n = issue.rpartition("#")
    p = gh.run("issue", "close", n, "--repo", repo, "--reason", "completed")
    name = _short(issue)
    print(f"{name} closed" if p.returncode == 0 else f"{name} not closed")
    return p.returncode == 0


def _short(issue):
    """repo#n of owner/repo#n."""
    return issue.split("/", 1)[-1]


def _delete_on_origin(b):
    ok, refusal = git.unpush(b)
    if refusal:
        print(refusal)
    git.fetch("origin")
    return ok
