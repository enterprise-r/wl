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
    workline.warn_dirty()
    if not workline.has_commits():
        print("-")
        return 0
    fork, base, repo = None, "origin/main", ()
    if opts.upstream:
        fork = gh.fork_of(git.stdout("remote", "get-url", "origin"))
        if not fork:
            print("gh failed" if fork is None else "origin not a fork")
            return 1
        base, repo = fork["main"], ("--repo", fork["parent"])
    if refusal := _refusal(b, base, fork, opts.no_draft):
        print(refusal)
        return 1

    fields = "number,isDraft"
    pr = gh.fork_pr(fork, b, fields) if fork else gh.open_pr(b, fields)
    if pr is None:
        print("gh failed")
        return 1
    n, draft = str(pr.get("number", "")), pr.get("isDraft")
    if opts.no_draft and draft:
        print(f"#{n} is a draft, ready it")
        return 1

    existing = gh.pr_body(n, *repo) if n and not opts.replace_closes else ""
    if existing is None:
        print("gh failed")
        return 1
    body = gh.new_body(existing, opts.closes.replace(",", " ").split(), base=base)
    undo = opts.draft and draft is False
    if not opts.apply:
        if body:
            print(body)
    elif not _propose(b, fork, n, undo, body, opts):
        return 1
    if n:
        done(f"#{n} updated" + (", returned to draft" if undo else ""), opts.apply)
    else:
        done(f"{b} opened " + ("for review" if opts.no_draft else "as a draft"), opts.apply)
    return 0


def _refusal(b, base, fork, no_draft):
    """Why the workline cannot be proposed over base, on the parent of fork when there is one,
    or None. A fork's commits need no signature."""
    if git.rev_parse(f"origin/{b}") != git.rev_parse("HEAD"):
        return f"{b} not pushed, push it"
    if not git.is_ancestor(base, "HEAD"):
        if fork:
            return f"{b} not on {fork['parent']} main, sync and rebase it"
        return f"{b} not on origin/main, rebase it"
    if not fork and workline.has_unsigned(f"{base}..HEAD"):
        return f"{b} unsigned, sign it"
    if no_draft and (workline.fixups(base) or workline.untagged(base)):
        return f"{b} not folded, ready --no-gh first"
    return None


def _propose(b, fork, n, undo, body, opts):
    """Open or update the pull request, on the parent of fork when there is one, as opts.user
    when set, and print its URL. Returns False once said why gh could not."""
    env = dict(os.environ)
    if opts.user:
        token = gh.run("auth", "token", "--user", opts.user)
        if token.returncode != 0:
            print(f"{opts.user} not logged in, gh auth login")
            return False
        env["GH_TOKEN"] = token.stdout.strip()

    repo, head = (("--repo", fork["parent"]), f"{fork['owner']}:{b}") if fork else ((), b)
    if n:
        p = gh.run("pr", "edit", n, *repo, "--body", body, env=env)
    else:
        as_draft = [] if opts.no_draft else ["--draft"]
        how = ("--base", "main", "--head", head, "--title", b, "--body", body)
        p = gh.run("pr", "create", *repo, *as_draft, *how, env=env)
    if p.returncode != 0:
        print(p.stderr.strip().partition("\n")[0] or "gh failed")
        return False
    if undo and gh.hushed("pr", "ready", n, *repo, "--undo", env=env).returncode != 0:
        print(f"#{n} not a draft")
        return False
    print(p.stdout.strip())
    return True
