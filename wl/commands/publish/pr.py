"""pr: open or update the pull request."""

import os

from ... import gh, git, workline
from ...output import done

OPTS = {"--apply", "--closes", "--replace-closes", "--draft"}


def run(opts):
    if not opts.gh:
        print("pr needs gh, drop GH=0")
        return 1
    b, rc = workline.current()
    if rc is not None:
        return rc
    if not git.fetch("origin"):
        return 1
    workline.warn_dirty()
    if not workline.has_commits():
        print("-")
        return 0
    if refusal := _refusal(b, opts.no_draft):
        print(refusal)
        return 1

    found = _open_pr(b)
    if found is None:
        print("gh failed")
        return 1
    n, draft = found
    if opts.no_draft and draft == "true":
        print(f"#{n} is a draft, ready it")
        return 1

    existing = gh.pr_body(n) if n and not opts.replace_closes else ""
    if existing is None:
        print("gh failed")
        return 1
    body = gh.new_body(existing, opts.closes.replace(",", " ").split())
    undo = opts.draft and draft == "false"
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


def _refusal(b, no_draft):
    """Why the workline cannot be proposed as it is, or None."""
    if git.rev_parse(f"origin/{b}") != git.rev_parse("HEAD"):
        return f"{b} not pushed, push it"
    if not git.is_ancestor("origin/main", "HEAD"):
        return f"{b} not on origin/main, rebase it"
    if workline.has_unsigned("origin/main..HEAD"):
        return f"{b} unsigned, sign it"
    if no_draft and (workline.fixups() or workline.untagged()):
        return f"{b} not folded, ready --no-gh first"
    return None


def _open_pr(b):
    """(number, "true" when a draft) of the open pull request, both empty when there is none,
    or None when gh failed."""
    fields = "number,isDraft,isCrossRepository"
    query = gh.FIRST_OWN + r' | "\(.number) \(.isDraft)"'
    p = gh.run("pr", "list", "--state", "open", "--head", b, "--json", fields, "-q", query)
    if p.returncode != 0:
        return None
    n, draft, *_ = [*p.stdout.split(), "", ""]
    return n, draft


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
        how = (*as_draft, "--base", "main", "--head", b, "--title", b, "--body", body)
        p = gh.run("pr", "create", *how, env=env)
    if p.returncode != 0:
        if error := p.stderr.partition("\n")[0]:
            print(error)
        return False
    if undo and gh.hushed("pr", "ready", n, "--undo", env=env).returncode != 0:
        print(f"#{n} not a draft")
        return False
    print(p.stdout.strip())
    return True
