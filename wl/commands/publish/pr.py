"""pr: open or update the pull request."""

import functools

from ... import gh, git
from ...plan import Plan, Refusal, Step

OPTS = {"--apply", "--closes", "--replace-closes", "--draft", "--upstream"}


def unfit(opts):
    return None if opts.gh else "pr needs gh, drop GH=0"


def decide(w, opts):
    b = w.branch
    if refusal := _refusal(w, opts):
        return Refusal(refusal)
    n = str(w.pr.get("number", ""))
    body = w.pr_body(opts.closes, opts.replace_closes)

    def preview():
        return [body] if body else []

    if not n:
        act = functools.partial(_open, b, body, opts.user)
        return Plan(Step(f"{b} opened as a draft", act, preview))
    undo = opts.draft and w.pr.get("isDraft") is False
    act = functools.partial(_update, n, body, undo, opts.user)
    done = f"#{n} updated" + (", returned to draft" if undo else "")
    return Plan(Step(done, act, preview))


def _refusal(w, opts):
    """Why the workline cannot be proposed as it is, or None. From a fork, its commits need no
    signature."""
    b = w.branch
    if why := w.off_main():
        return why
    if not opts.upstream and (why := w.sign_first()):
        return why
    if not w.remote:
        return f"{b} not pushed, push it"
    if w.remote != w.tip:
        how = "ahead of" if w.has_remote() else "differs from"
        return f"{b} {how} origin/{b}, push it"
    return None


def _open(b, body, user):
    return [gh.create_pr(b, body, True, user)]


def _update(n, body, undo, user):
    """Update pull request n, as user when set, and return its URL."""
    env = gh.user_env(user)
    p = gh.run("pr", "edit", n, "--body", body, env=env)
    gh.need(p)
    if undo:
        undone = gh.hushed("pr", "ready", n, "--undo", env=env)
        git.need(undone.returncode == 0, f"#{n} not a draft")
    return [p.stdout.strip()]
