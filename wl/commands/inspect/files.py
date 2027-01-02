"""files: files changed over origin/main and not yet pushed."""

from ... import git, parse
from ...output import emit

OPTS = {"--json"}


def run(opts):
    """Each changed file, with its letter over origin/main and over the upstream. All of a
    branch with no upstream is to push."""
    bases = [ref for ref in (git.ORIGIN_MAIN, "@{u}") if git.has_ref(ref)]
    if not all(git.stdout("merge-base", ref, "HEAD") for ref in bases):
        print("no merge base")
        return 1
    over_main = _letters(git.ORIGIN_MAIN) if git.ORIGIN_MAIN in bases else {}
    to_push = _letters("@{u}") if "@{u}" in bases else over_main
    files = [
        {"path": path, "main": over_main.get(path), "push": to_push.get(path)}
        for path in sorted({*over_main, *to_push})
    ]
    if opts.json:
        emit({"files": files})
    elif not files:
        print("-")
    else:
        for f in files:
            print(f"{f['main'] or '-'}{f['push'] or '-'} {f['path']}")
    return 0


def _letters(base):
    """{path: letter} of what HEAD changes over base."""
    return parse.name_status(git.read("diff", "--name-status", "-z", f"{base}...HEAD"))
