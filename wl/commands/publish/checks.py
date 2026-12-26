"""checks: show the checks and review state of the pull request."""

from ... import gh, git, workline
from ...output import emit

OPTS = {"--wait", "--json", "--upstream"}


def run(opts):
    if not opts.gh:
        print("checks needs gh, drop GH=0")
        return 1
    b = git.head_branch()
    if not b:
        print("detached")
        return 1
    tip = git.rev_parse(git.head_ref(b)) if b != "main" else None
    prs = [] if b == "main" else gh.pr_states(b)
    if prs is None:
        print("gh failed")
        return 1
    if not prs:
        _print_none(b, opts.json)
        return 0

    pr = prs[0]
    if opts.wait:
        pr = gh.settle(b, pr)
        if pr is None:
            print("gh failed")
            return 1

    since = ""
    if tip and git.has_ref(git.ORIGIN_MAIN):
        since = workline.since_review(pr["reviewed"], tip)
        if since is None:
            print("fetch failed")
            return 1

    if opts.json:
        emit(
            {
                "branch": b,
                **{k: pr[k] for k in ("number", "url", "draft", "checks", "review")},
                "since": since or None,
                "closes": pr["closes"],
            }
        )
    else:
        print(f"#{pr['number']} {pr['url']} {', '.join(_words(pr, since))}")
    return 1 if gh.checks(pr) == "failed" or pr["review"] == "changes requested" else 0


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


def _words(pr, since):
    words = [
        "draft" if pr["draft"] else "",
        pr["review"],
        "changed since review" if since == "changed" else "",
        "closes " + " ".join(pr["closes"]) if pr["closes"] else "",
        gh.check_words(pr["checks"]),
    ]
    return filter(None, words)
