"""status: branch, uncommitted, ahead/behind and pull request."""

import io
from contextlib import redirect_stdout

from ... import gh, git
from ...output import member, na, plus_minus

OPTS = {"--local", "--field", "--no-gh", "--json"}


def run(opts):
    if opts.field:
        return FIELDS[opts.field](opts)
    if opts.json:
        return max(fn(opts) for fn in FIELDS.values())
    codes = []
    for name, fn in FIELDS.items():
        text = io.StringIO()
        with redirect_stdout(text):
            codes.append(fn(opts))
        print(f"{name} {text.getvalue().strip() or '-'}")
    return max(codes)


def _branch(opts):
    b = git.head_branch()
    if opts.json:
        member("branch", b)
    else:
        print(b or "detached")
    return 0


def _dirty(opts):
    status = git.stdout("status", "--porcelain", "--untracked-files=all", strip=False) or ""
    count = len(status.splitlines())
    if opts.json:
        member("dirty", count)
    elif count:
        print(count)
    return 0


def _line(opts):
    if not opts.local and not git.fetch():
        print("fetch failed")
        return 1
    if not plus_minus("line", "HEAD...@{u}", opts.json):
        na("line", "!PUSH", opts.json)
    return 0


def _main(opts):
    if git.has_ref("origin/main"):
        plus_minus("main", "HEAD...origin/main", opts.json)
    else:
        na("main", "no main", opts.json)
    return 0


def _pr(opts):
    b = git.head_branch() if opts.gh else None
    if not b or b == "main":
        na("pr", "-", opts.json)
        return 0
    prs = gh.prs("open", "number", "--head", b)
    if prs is None:
        print("gh failed")
        return 1
    if not prs:
        na("pr", "-", opts.json)
        return 0
    url = (git.stdout("remote", "get-url", "origin") or "").removesuffix(".git")
    ref = f"{url.rsplit('/', 1)[-1]}#{prs[0]['number']}"
    if opts.json:
        member("pr", ref)
    else:
        print(ref)
    return 0


FIELDS = {
    "branch": _branch,
    "dirty": _dirty,
    "line": _line,
    "main": _main,
    "pr": _pr,
}
