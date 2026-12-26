"""close: fast-forward main to the workline, then delete it."""

from ... import gh, git, workline
from ...output import done, log_lines

OPTS = {"--apply", "--no-merge", "--no-gh", "--review"}
MAINTAINER = True  # it refuses UPSTREAM=1
WORKLINE = "[<w>]"


def run(opts):
    b, rc = workline.current()
    if rc is not None:
        return rc
    if not workline.fetch("origin"):
        return 1
    if not git.has_ref(git.ORIGIN_MAIN):
        print("no origin/main")
        return 1
    local = git.rev_parse(git.head_ref(b))
    remote = git.rev_parse(git.remote_ref(b))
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
    if lands and opts.review and not opts.gh:
        print("close --review needs gh, drop GH=0")
        return 1
    if git.main_ahead():
        print("main has local commits, switch to main to resolve")
        return 1
    acting = opts.apply or (not lands and not opts.no_merge)
    if acting:
        git.wipe(opts.bin)
        if not git.tracked_clean():
            print("dirty")
            return 1
    workline.warn_dirty()
    n, issues = "", []  # GitHub closes the pull request of a landing itself
    if lands:
        if not local or (remote and local != remote):
            print(f"{b} differs from origin/{b}")
            return 1
        issues = _land(b, local, opts)
        if issues is None:
            return 1
    elif acting:
        found = _open_pr(b, opts.gh)
        if found is None:
            return 1
        n, issues = found
    if not acting:
        return _list_close(b, tips, issues, opts)

    ok = True
    if not opts.no_merge:  # before switching, so that a refusal there orphans none
        if n:
            ok &= _close_pr(n, "Landed on main")
        for issue in issues:
            ok &= _close_issue(issue)
    if not git.switch_main():
        print("main blocked")
        return 1
    if opts.no_merge and n:
        ok &= _close_pr(n, "Abandoned")
    if remote:
        ok &= _delete_on_origin(b, remote)
    if local and not workline.delete_branch(b, local):
        return 1
    git.drop_lease(b)
    print(f"{b} discarded" if opts.no_merge else f"{b} closed")
    return 0 if ok else 1


def _list_close(b, tips, issues, opts):
    """Print what closing would, after the commits a discard loses. Returns the exit code."""
    if opts.no_merge:
        log_lines("--format=discarded %h %s", *tips, "--not", git.ORIGIN_MAIN)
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
    if not git.is_ancestor(git.ORIGIN_MAIN, sha):
        print(f"{b} not on origin/main, rebase it")
        return None
    issues = _accepted_issues(b, sha, opts.review) if opts.gh else _finished_issues(b, sha)
    if issues is None:
        return None
    if opts.apply:
        if not workline.push(f"{sha}:{git.head_ref('main')}"):
            return None
    done(f"{b} fast-forwarded", opts.apply)
    return issues


def _accepted_issues(b, sha, review):
    """The issues of an open pull request on main that may land at sha, or None once said why
    not. With review, a maintainer must have approved a commit that changes origin/main as sha
    does."""
    prs = gh.pr_states(b)
    if prs is None:
        print("gh failed")
        return None
    refusal = [f"{b} has no open pull request"]
    for pr in prs:
        refusal = _pr_refusal(pr, sha, review)
        if not refusal:
            return pr["closes"]
    print("\n".join(refusal))
    return None


def _pr_refusal(pr, sha, review):
    """The lines saying why a pull request may not land at sha, none when it may."""
    n, head = pr["number"], pr["head"]
    if head != sha:
        return [f"#{n} is at {head[:7]}, not {sha[:7]}"]
    lines = []
    if pr["draft"]:
        lines.append(f"#{n} is a draft, ready it")
    if pr["review"] == "changes requested":
        lines.append(f"#{n} has changes requested")
    elif review:
        lines += _review_refusal(pr, sha)
    checks = gh.check_words(pr["checks"])
    if checks == "no checks" and git.has_workflows(sha):
        lines.append(f"#{n} no checks, its workflows have not run")
    elif checks not in ("checks passed", "no checks"):
        lines.append(f"#{n} {checks}")
    return lines


def _review_refusal(pr, sha):
    """The lines saying why no maintainer's approval lets pr land at sha, none when one does."""
    n, approved = pr["number"], []
    for login, oid in pr["approvals"]:
        maintains = gh.maintains(login)
        if maintains is None:
            return ["gh failed"]
        if maintains:
            approved.append(oid)
    if not approved:
        return [f"#{n} not approved by a maintainer, review it"]
    if sha in approved:
        return []
    fetch_failed = False
    for oid in approved:
        since = workline.since_review(oid, sha)
        if since == "unchanged":
            return []
        fetch_failed |= since is None
    return ["fetch failed"] if fetch_failed else [f"#{n} changed since review"]


def _finished_issues(b, sha):
    """No issues, git alone knowing none, or None once said what ready or sign would still do."""
    if workline.has_unsigned(f"{git.ORIGIN_MAIN}..{sha}"):
        print(f"{b} unsigned, sign it")
        return None
    if todo := workline.fixups(sha) + workline.untagged(sha):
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


def _delete_on_origin(b, expected):
    ok, refusal = git.unpush(b, expected)
    if refusal:
        print(refusal)
    return ok
