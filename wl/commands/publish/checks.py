"""checks: show the checks and review state of the pull request."""

import time

from ... import gh, git
from ...output import emit

OPTS = {"--wait", "--json"}
PENDING = ("waiting", "running")
HEAD_WAIT = 30


def run(opts):
    if not opts.gh:
        print("checks needs gh, drop GH=0")
        return 1
    b = git.head_branch()
    if not b:
        print("detached")
        return 1
    prs = [] if b == "main" else gh.pr_states(b)
    if prs is None:
        print("gh failed")
        return 1
    if not prs:
        _print_none(b, opts.json)
        return 0

    pr = prs[0]
    if opts.wait:
        pr = _wait_head(b, pr)
        if pr is None:
            print("gh failed")
            return 1
    while opts.wait and _state(pr) in PENDING:
        if _state(pr) == "running":
            gh.run("pr", "checks", str(pr["number"]), "--watch")
        prs = gh.pr_states(b)
        if not prs:
            print("gh failed")
            return 1
        pr = prs[0]
        if _state(pr) in PENDING:  # gh may see them done when wl does not
            time.sleep(5)

    since = None
    if pr["reviewed"] and git.has_ref("origin/main"):
        if not _fetch_commit(pr["reviewed"]):
            print("fetch failed")
            return 1
        same = git.patch_id(pr["reviewed"]) == git.patch_id("HEAD")
        since = "unchanged" if same else "changed"

    if opts.json:
        emit(
            {
                "branch": b,
                **{k: pr[k] for k in ("number", "url", "draft", "checks", "review")},
                "since": since,
                "closes": pr["closes"],
            }
        )
    else:
        print(f"#{pr['number']} {pr['url']} {', '.join(_words(pr, since))}")
    return 1 if _state(pr) == "failed" else 0


def _state(pr):
    return (pr["checks"] or {}).get("state")


def _wait_head(b, pr):
    """Wait briefly for the PR head to catch up to origin/<b> after a push, or None on gh error."""
    remote = git.rev_parse(f"refs/remotes/origin/{b}")
    if not remote or not pr["head"] or pr["head"] == remote:
        return pr
    if git.fetch("origin"):
        remote = git.rev_parse(f"refs/remotes/origin/{b}")
    deadline = time.monotonic() + HEAD_WAIT
    while remote and pr["head"] and pr["head"] != remote and time.monotonic() < deadline:
        time.sleep(2)
        prs = gh.pr_states(b)
        if not prs:
            return None
        pr = prs[0]
    return pr


def _print_none(b, as_json):
    if as_json:
        emit(
            {
                "branch": b,
                **dict.fromkeys(
                    ("number", "url", "draft", "checks", "review", "since", "closes")
                ),
            }
        )
    elif b == "main":
        print("-")
    else:
        print(f"{b} has no open pull request")


def _fetch_commit(sha):
    """Fetch a commit a rewrite may have left behind, unless it is here. True when it is."""
    return git.ok("cat-file", "-e", f"{sha}^{{commit}}") or git.do(
        "fetch", "--quiet", "--no-auto-maintenance", "origin", sha
    )


def _words(pr, since):
    words = [
        "draft" if pr["draft"] else "",
        pr["review"],
        "changed since review" if since == "changed" else "",
        "closes " + " ".join(pr["closes"]) if pr["closes"] else "",
        gh.check_words(pr["checks"]),
    ]
    return filter(None, words)
