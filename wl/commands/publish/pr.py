"""pr: open or update the pull request."""

import os

from ... import gh, git, workline
from ...output import done

OPTS = {"--apply", "--closes", "--replace-closes", "--draft", "--upstream"}


def run(opts):
    if not opts.gh:
        print("pr needs gh, drop GH=0")
        return 1
    b, rc = workline.current()
    if rc is not None:
        return rc
    if not workline.fetch("origin"):
        return 1
    if not git.has_ref(git.ORIGIN_MAIN):
        print("no origin/main")
        return 1
    workline.warn_dirty()
    tip = git.rev_parse(git.head_ref(b))
    if not tip or not workline.has_commits(tip):
        print("-")
        return 0
    if refusal := _refusal(b, tip, opts.no_draft):
        print(refusal)
        return 1

    pr = gh.open_pr(b, "number,isDraft")
    if pr is None:
        print("gh failed")
        return 1
    n, draft = str(pr.get("number", "")), pr.get("isDraft")
    if opts.no_draft and draft:
        print(f"#{n} is a draft, ready it")
        return 1

    existing = gh.pr_body(n) if n and not opts.replace_closes else ""
    if existing is None:
        print("gh failed")
        return 1
    body = gh.new_body(existing, opts.closes.replace(",", " ").split(), tip)
    undo = opts.draft and draft is False
    if not opts.apply:
        if body:
            print(body)
    elif not _propose(b, n, undo, body, opts):
        return 1
    if n:
        done(f"#{n} updated" + (", returned to draft" if undo else ""), opts.apply)
    else:
        done(f"{b} opened " + ("for review" if opts.no_draft else "as a draft"), opts.apply)
    return 0


def _refusal(b, tip, no_draft):
    """Why the workline cannot be proposed as it is, or None. From a fork, its commits need no
    signature."""
    remote = git.rev_parse(git.remote_ref(b))
    if not remote:
        return f"{b} not pushed, push it"
    if remote != tip:
        how = "ahead of" if git.is_ancestor(remote, tip) else "differs from"
        return f"{b} {how} origin/{b}, push it"
    if gh.FORK and not git.is_ancestor(gh.FORK["main"], git.ORIGIN_MAIN):
        return f"origin/main behind {gh.FORK['parent']}'s main, up it"
    if not git.is_ancestor(git.ORIGIN_MAIN, tip):
        return f"{b} not on origin/main, rebase it"
    if not gh.FORK and workline.has_unsigned(f"{git.ORIGIN_MAIN}..{tip}"):
        return f"{b} unsigned, sign it"
    if no_draft and (workline.fixups(tip) or workline.untagged(tip)):
        return f"{b} not folded, ready --no-gh first"
    return None


def _propose(b, n, undo, body, opts):
    """Open or update the pull request, as opts.user when set, and print its URL. Returns False
    once said why gh could not."""
    env = dict(os.environ)
    if opts.user:
        token = gh.run("auth", "token", "--user", opts.user)
        if token.returncode != 0:
            print(f"{opts.user} not logged in, gh auth login")
            return False
        env["GH_TOKEN"] = token.stdout.strip()

    if n:
        p = gh.run("pr", "edit", n, "--body", body, env=env)
    else:
        as_draft = [] if opts.no_draft else ["--draft"]
        head = f"{gh.FORK['owner']}:{b}" if gh.FORK else b
        how = (*as_draft, "--base", "main", "--head", head, "--title", b, "--body", body)
        p = gh.run("pr", "create", *how, env=env)
    if p.returncode != 0:
        print(p.stderr.strip().partition("\n")[0] or "gh failed")
        return False
    if undo and gh.hushed("pr", "ready", n, "--undo", env=env).returncode != 0:
        print(f"#{n} not a draft")
        return False
    print(p.stdout.strip())
    return True
