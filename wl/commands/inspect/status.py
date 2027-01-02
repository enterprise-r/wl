"""status: branch, uncommitted, ahead/behind and pull request."""

from ... import gh, git
from ...output import emit, format_plus_minus, plus_minus

OPTS = {"--local", "--field", "--no-gh", "--json", "--upstream"}


def run(opts):
    names = [opts.field] if opts.field else list(FIELDS)
    out, code = {}, 0
    for name in names:
        rc, val, text = FIELDS[name](opts)
        if rc != 0:
            code = max(code, rc)
            print(text if (opts.json or opts.field) else f"{name} {text}")
        elif opts.json:
            out[name] = val
        elif opts.field:
            if text:
                print(text)
        else:
            print(f"{name} {text or '-'}")
    if opts.json and out:
        emit(out)
    return code


def _branch(_opts):
    b = git.head_branch()
    return 0, b, b or "detached"


def _dirty(_opts):
    status = git.stdout("status", "--porcelain", "--untracked-files=all", strip=False) or ""
    count = len(status.splitlines())
    return 0, count, str(count) if count else ""


def _line(opts):
    if not opts.local and not git.fetch():
        return 1, None, "fetch failed"
    counts = plus_minus("HEAD...@{u}")
    if counts is None:
        b = git.head_branch()
        if not b:
            return 0, None, "!HEAD"
        if git.upstream_gone(b):
            return 0, "gone", "!GONE"
        return 0, "unpushed", "!PUSH"
    return 0, counts, format_plus_minus(counts)


def _main(_opts):
    if not git.has_ref(git.ORIGIN_MAIN):
        return 0, None, "no origin/main"
    counts = plus_minus(f"HEAD...{git.ORIGIN_MAIN}")
    if counts is None:
        return 0, None, "no HEAD"
    return 0, counts, format_plus_minus(counts)


def _pr(opts):
    b = git.head_branch() if opts.gh else None
    if not b or b == "main":
        return 0, None, "-"
    try:
        pr = gh.open_pr(b, "number,isDraft,reviewDecision,reviews")
    except git.Failed as e:  # the other fields are still to print
        return 1, None, str(e)
    if not pr:
        return 0, None, "!PR"
    review = gh.review_state(pr)
    val = {
        "name": f"{gh.repository().rsplit('/', 1)[-1]}#{pr['number']}",
        "draft": bool(pr.get("isDraft")),
        "review": review if review in ("approved", "changes requested") else None,
    }
    words = (val["name"], "draft" if val["draft"] else None, val["review"])
    return 0, val, " ".join(w for w in words if w)


FIELDS = {
    "branch": _branch,
    "dirty": _dirty,
    "line": _line,
    "main": _main,
    "pr": _pr,
}
