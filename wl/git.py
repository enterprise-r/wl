"""Git operations for wl: running git, refs, the working tree, the lease of a rewrite and the
undo slot."""

import os
import re
import subprocess
import sys
from pathlib import Path

ORIGIN_MAIN = "refs/remotes/origin/main"
# --no-all: git refuses --atomic over several remotes, as fetch.all has a fetch naming none.
FETCH = ("fetch", "--prune", "--atomic", "--no-all", "--quiet", "--no-auto-maintenance")
PUSH = ("-c", "advice.pushUpdateRejected=false", "push", "--quiet")
# Remote messages a push may print, each a block of remote: lines with at most one blank one
# either side, and the indicator it says them with.
REMOTE_RULES = (
    (
        "!PR",
        re.compile(
            rb"^(?:remote:[ \t]*\n)?"
            rb"remote: Create a pull request for '([^'\n]+)' on GitHub by visiting:[ \t]*\n"
            rb"remote:[ \t]+https?://\S+/pull/new/\1[ \t]*\n"
            rb"(?:remote:[ \t]*\n)?",
            re.M,
        ),
    ),
)


class Failed(Exception):
    """git or gh failed, its error on stderr: wl prints what this says, if anything, and
    exits 1."""


def need(done, said=""):
    """Stop wl, saying said, unless done. Only where stopping leaves no work half done."""
    if not done:
        raise Failed(said)


def head_ref(branch):
    return f"refs/heads/{branch}"


def remote_ref(branch):
    return f"refs/remotes/origin/{branch}"


def run(*args, input=None, stderr=None):
    """Run a git command and return CompletedProcess, letting its errors through."""
    return subprocess.run(
        ["git", "-c", "log.showSignature=false", *args],
        input=input,
        check=False,
        stdout=subprocess.PIPE,
        stderr=stderr,
        text=True,
    )


def read(*args):
    """Return stdout of a git command wl cannot go on without, letting its errors through."""
    p = run(*args)
    need(p.returncode == 0)
    return p.stdout


def _ask(*args):
    """Run a git probe. It answers by exit 0 or 1, its errors dropped; any other exit is git's
    failure, and stops wl under its error. A state where git exits otherwise, as on a missing
    commit, is the caller's to rule out first."""
    p = run(*args, stderr=subprocess.PIPE)
    if p.returncode not in (0, 1):
        sys.stderr.write(p.stderr)
        raise Failed
    return p


def stdout(*args):
    """Ask git for something: its stripped stdout, or None when it exits 1 for none. Where none
    is no answer, use read."""
    p = _ask(*args)
    return p.stdout.strip() if p.returncode == 0 else None


def _out(*args):
    """Run git, letting stderr through, and return stripped stdout on success, else None."""
    p = run(*args)
    return p.stdout.strip() if p.returncode == 0 else None


def ok(*args):
    """Ask git a question: True if it exits 0, False if 1."""
    return _ask(*args).returncode == 0


def attempt(*args):
    """Have git act where wl goes on alike when it cannot, its errors dropped."""
    run(*args, stderr=subprocess.DEVNULL)


def do(*args):
    """Have git act: True if it exits 0, else its errors are on stderr. A hook may fail
    without a word: the caller of a command that runs hooks says what failed."""
    return run(*args).returncode == 0


def fast_forward(target):
    """Fast-forward the current branch to target: True if it did, else git's error is on
    stderr, without its advice on diverged branches."""
    return do("-c", "advice.diverging=false", "merge", "--quiet", "--ff-only", target)


def fetch(*args):
    return do(*FETCH, *args)


def on_origin(branch):
    """Ask origin whether it has branch, or None when it cannot be reached, git's error on
    stderr."""
    p = run("ls-remote", "--exit-code", "origin", head_ref(branch))
    return {0: True, 2: False}.get(p.returncode)


def version():
    """The version `git version` prints (`git version <v> ...`)."""
    return read("version").split()[2]


def too_old():
    """True when git is older than 2.45, the oldest wl supports; fetch --no-all needs 2.44."""
    major, minor = version().split(".")[:2]
    return (int(major), int(minor)) < (2, 45)


def head_branch():
    """Return current branch short name, or None if detached."""
    ref = stdout("symbolic-ref", "--quiet", "HEAD") or ""
    return ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else None


def rebase_state(name, cwd="."):
    """The lines of file name of a rebase in progress in the worktree at cwd, of either
    backend, or None."""
    for folder in ("rebase-merge", "rebase-apply"):
        found = read("-C", cwd, "rev-parse", "--git-path", f"{folder}/{name}")
        path = Path(cwd, found.rstrip("\n"))
        try:
            return path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
    return None


def rebasing():
    """True when a git rebase is in progress, as git status tells it: a rebase-merge folder,
    or a rebase-apply folder without the applying file of git am."""
    merge = Path(read("rev-parse", "--git-path", "rebase-merge").rstrip("\n"))
    apply = Path(read("rev-parse", "--git-path", "rebase-apply").rstrip("\n"))
    return merge.is_dir() or (apply.is_dir() and not (apply / "applying").exists())


def rebase_branch():
    """Short branch name of an in-progress rebase, or None."""
    head = (rebase_state("head-name") or [""])[0]
    return head.removeprefix("refs/heads/") if head.startswith("refs/heads/") else None


def has_ref(ref):
    return ok("rev-parse", "--verify", "--quiet", ref)


def has_branch(branch):
    """Return True if branch exists locally."""
    return ok("show-ref", "--verify", "--quiet", head_ref(branch))


def upstream(branch):
    """The ref branch tracks, there or gone, or "" for none."""
    return read("for-each-ref", "--format=%(upstream)", head_ref(branch)).strip()


def upstream_gone(branch):
    """True when branch tracks an upstream whose ref is gone."""
    ref = upstream(branch)
    return bool(ref) and not has_ref(ref)


def rev_parse(ref, *extra):
    return stdout("rev-parse", "--verify", "--quiet", *extra, ref)


def has_workflows(commit):
    """True when the tree of commit has GitHub workflows."""
    return bool(read("ls-tree", "--full-tree", "--name-only", commit, ".github/workflows/"))


def is_ancestor(anc, desc):
    return ok("merge-base", "--is-ancestor", anc, desc)


def on_main(commit):
    """True when origin/main contains commit, which may not be in this clone."""
    return ok("cat-file", "-e", commit) and is_ancestor(commit, ORIGIN_MAIN)


def merge_base(ref, commit="HEAD"):
    """The merge-base of ref and commit, or None when they share no history or either is
    missing."""
    if not (has_ref(ref) and has_ref(commit)):
        return None
    return stdout("merge-base", ref, commit)


def landed(commit, merged_shas=()):
    """True when origin/main contains commit, merging it into origin/main changes nothing,
    every commit over origin/main makes the same change as one there, or its SHA is in
    merged_shas."""
    base = merge_base(ORIGIN_MAIN, commit)
    if base and (
        is_ancestor(commit, ORIGIN_MAIN)
        or _merges_to_nothing(commit)
        or _patches_on_main(base, commit)
    ):
        return True
    return bool(merged_shas) and rev_parse(commit) in merged_shas


def _merges_to_nothing(commit):
    """True when merging commit into origin/main changes nothing."""
    merge = stdout("merge-tree", "--write-tree", ORIGIN_MAIN, commit)  # None on conflicts
    return merge == rev_parse(f"{ORIGIN_MAIN}^{{tree}}")


def _patches_on_main(base, commit):
    """True when base..commit, base its merge-base with origin/main, has no merge commit and
    each of its commits makes, whitespace included, the same change as one on origin/main since
    they forked."""
    if read("rev-list", "--merges", f"{base}..{commit}"):
        return False
    log = ("log", "-p", "--no-merges")
    return _patch_ids(*log, f"{base}..{commit}") <= _patch_ids(*log, f"{base}..{ORIGIN_MAIN}")


def _patch_ids(*args):
    """The verbatim patch-ids of what git prints, run with args. --verbatim implies --stable
    (ignores line numbers and file order so rebases match) while keeping whitespace so
    indentation or spacing changes invalidate a review."""
    plain = ("--no-color", "--no-ext-diff")
    config = ("-c", "log.showSignature=false")
    diff = subprocess.run(["git", *config, *args, *plain], check=False, stdout=subprocess.PIPE)
    need(diff.returncode == 0)
    ids = subprocess.run(
        ["git", "patch-id", "--verbatim"],
        input=diff.stdout,
        check=False,
        stdout=subprocess.PIPE,
    )
    need(ids.returncode == 0)
    return {line.split()[0] for line in ids.stdout.splitlines()}


def main_ahead(origin_main=ORIGIN_MAIN):
    """True when local main has commits origin_main does not."""
    return has_branch("main") and not is_ancestor(head_ref("main"), origin_main)


def switch_to(branch, target, *, set_upstream=False):
    """Switch to branch fast-forwarded to target, or created there tracking origin/<branch>:
    True if git did, else its error is on stderr. Sets upstream when set_upstream or new."""
    ref = head_ref(branch)
    was = rev_parse(ref)
    if not was:
        return do("switch", "--quiet", "--no-track", "-c", branch, target) and track(branch)
    if not do("fetch", "--quiet", "--no-auto-maintenance", ".", f"{target}:{ref}"):
        return False
    if not do("switch", "--quiet", branch):
        if was != target and head_branch() != branch:
            attempt("update-ref", ref, was, target)
        return False
    return not set_upstream or track(branch)


def switch_main(target):
    """Switch to main fast-forwarded to target, or created there tracking origin/main: True if
    git did, else its error is on stderr."""
    return switch_to("main", target)


def patch_id(commit):
    """The patch-id of what commit changes over origin/main, in a set, empty for no change."""
    return _patch_ids("diff", f"{ORIGIN_MAIN}...{commit}")


def tracked_clean():
    return not read("status", "--porcelain", "--untracked-files=no")


def dirty():
    """Return True if the working tree has uncommitted or untracked changes."""
    return bool(read("status", "--porcelain", "--untracked-files=normal"))


def wipe(enabled):
    """Reset working tree and clean untracked files when enabled (BIN=1), git saying what it
    could not."""
    if enabled:
        do("reset", "--quiet", "--hard", "HEAD")
        do("clean", "-fdq")


def _refs(*refs):
    """{ref: sha} of the existing refs among refs, read in one for-each-ref call."""
    if not refs:
        return {}
    out = read("for-each-ref", "--format=%(refname) %(objectname)", *refs)
    return dict(line.split() for line in out.splitlines())


def _ref_step(ref, new, old):
    """One update-ref --stdin instruction moving ref from old to new, None when absent."""
    if new and old:
        return f"update {ref} {new} {old}"
    if new:
        return f"create {ref} {new}"
    if old:
        return f"delete {ref} {old}"
    return f"verify {ref}"


def update_refs(*lines, stderr=None):
    """Commit lines in one atomic update-ref --stdin transaction: True if git did."""
    tx = "\n".join([*lines, ""])
    return run("update-ref", "--stdin", input=tx, stderr=stderr).returncode == 0


# The lease: origin/<branch> as last taken into <branch>. A forced push replaces nothing newer.


def _lease_ref(branch):
    return f"refs/wl/lease/{branch}"


def save_lease(branch):
    """Save origin/<branch> as the lease when <branch> contains it."""
    head, remote, lease = head_ref(branch), remote_ref(branch), _lease_ref(branch)
    found = _refs(head, remote, lease)
    local, origin = found.get(head), found.get(remote)
    if local and origin and is_ancestor(origin, local):
        update_refs(
            f"verify {head} {local}",
            f"verify {remote} {origin}",
            _ref_step(lease, origin, found.get(lease)),
        )


def track(branch):
    """Set origin/<branch> as the upstream of branch: True if git did."""
    return do("branch", "--quiet", f"--set-upstream-to={remote_ref(branch)}", branch)


def drop_refs(branch):
    """Delete the lease and the undo slot of branch once branch is gone."""
    update_refs(
        _ref_step(head_ref(branch), None, None),
        f"delete {_lease_ref(branch)}",
        f"delete {_slot_ref(branch)}",
        stderr=subprocess.DEVNULL,
    )


def lease_refusal(branch, remote, local):
    """The lines saying why origin/<branch>, at remote, may not be replaced, and git's forced
    push that would, only over remote; none when it is the saved lease or in local."""
    if is_ancestor(remote, local):
        return []
    saved = rev_parse(_lease_ref(branch))
    if saved == remote:
        return []
    log = read("log", "--reverse", "--format=origin %h %s", f"{local}..{remote}")
    short = read("rev-parse", "--short", remote).strip()
    why = "moved on origin since up" if saved else "never up"
    force = f"git push --force-with-lease={branch}:{short} origin {branch}"
    return [*log.splitlines(), f"{branch} {why}, rebase it or {force}"]


def push(branch, sha, commit, indicate=True):
    """Push commit as branch to origin over sha, None when absent: True if it did. Its stderr
    passes through byte for byte, but once it did, the remote messages of REMOTE_RULES, said as
    their indicators on a line when indicate. It is held until git exits, so the output of a
    pre-push hook comes only then."""
    target = head_ref(branch)
    lease = f"--force-with-lease={target}:{sha or ''}"
    p = subprocess.run(
        ["git", *PUSH, "origin", lease, f"{commit}:{target}"],
        check=False,
        capture_output=True,
    )
    said, found = p.stderr, []
    if p.returncode == 0:
        for indicator, pattern in REMOTE_RULES:
            said, n = pattern.subn(b"", said)
            if n:
                found.append(indicator)
    sys.stderr.flush()
    sys.stderr.buffer.write(said)
    sys.stderr.buffer.flush()
    if found and indicate:
        print(" ".join(found))
    return p.returncode == 0


def push_lease(branch, sha, commit, indicate=True):
    """Push commit as branch over origin at sha with lease, or only where origin has no branch
    when sha is None, and note it for undo: True if it did. indicate as push takes it."""
    if not push(branch, sha, commit, indicate=indicate):
        return False
    pushed(branch, sha)
    return True


def own_base(branch, remote):
    """Where local commits of branch start: the lease when branch contains it, else the
    merge-base with remote, and never before its merge-base with origin/main. None when branch
    and remote share no history."""
    local = head_ref(branch)
    base = stdout("merge-base", remote, local)
    if not base:
        return None
    saved = rev_parse(_lease_ref(branch))
    if saved and is_ancestor(saved, local):
        base = saved
    main = merge_base(ORIGIN_MAIN, local)
    return main if main and is_ancestor(base, main) else base


def unpush(branch, expected):
    """Delete origin/<branch> only if it is still at expected. Returns (ok, line): ok is False
    only when origin refused for a reason other than branch protection (GH013, GH006). line
    says why it is still there, empty when it is gone, also when another deleted it first, as
    GitHub does on merge. Removes any stale local remote-tracking ref when gone. Git speaks
    English, its reasons read by prefix."""
    target = head_ref(branch)
    p = subprocess.run(
        ["git", *PUSH, "origin", f"--force-with-lease={target}:{expected}", f":{target}"],
        check=False,
        env={**os.environ, "LC_ALL": "C"},
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if p.returncode == 0 or on_origin(branch) is False:
        attempt("update-ref", "-d", remote_ref(branch), expected)
        return True, ""
    if "GH013" in p.stdout or "GH006" in p.stdout:
        return True, f"kept origin/{branch} (protected)"
    lines = [line.strip() for line in p.stdout.splitlines()] or [""]
    reasons = [line for line in lines if line.startswith(("!", "error:", "fatal:"))]
    return False, f"origin/{branch} not deleted: {reasons[0] if reasons else lines[-1]}"


# The undo slot: where the last command to move <branch> or origin/<branch> moved them from, and
# the lease, for undo to put back. A commit of the empty tree, its parents keeping those commits,
# its message the command's name, then a line for each ref it moved: `tip <sha>`, `lease <sha>`
# and `origin <sha> <sha>`, the tip it found and the tip it left there, `-` for none.

# What this run of wl did that the slot keeps: origin/<branch> as its first push found it, by
# branch, and the branches whose rebase it handed off.
PUSHED = {}
HANDED_OFF = set()


def _slot_ref(branch):
    return f"refs/wl/undo/{branch}"


def pushed(branch, sha):
    """Note that a push replaced origin/<branch> at sha, None when absent."""
    PUSHED.setdefault(branch, sha)


def refs_of(*branches):
    """{branch: (tip, lease, slot)} of branches, read in one for-each-ref call."""
    triples = {b: (head_ref(b), _lease_ref(b), _slot_ref(b)) for b in branches}
    found = _refs(*(r for refs in triples.values() for r in refs))
    return {b: tuple(found.get(r) for r in refs) for b, refs in triples.items()}


def save_slot(branch, command, tip, lease, old_slot, *, err=False):
    """Start the slot of branch from tip and lease, as they were before command ran, when it
    moved the tip or origin/<branch>, or handed off a rebase. Returns False once said that git
    could not tell."""
    try:
        moved = _moved(branch, tip, lease)
    except Failed:
        _not_saved(branch, err)
        return False
    if moved:
        write_slot(branch, command, moved, old_slot, err=err)
    return True


def _moved(branch, tip, lease):
    """What a command moved of branch since tip and lease, as its slot holds it, {} for
    nothing to undo."""
    head, remote, lease_r = head_ref(branch), remote_ref(branch), _lease_ref(branch)
    found = _refs(head, remote, lease_r)
    now = found.get(head)
    moved = {}
    if tip and (now != tip or branch in HANDED_OFF):
        moved["tip"] = [tip]
    if branch in PUSHED and (origin := found.get(remote)) != PUSHED[branch]:
        moved["origin"] = [PUSHED[branch], origin]
    if not now or not moved:
        return {}
    if found.get(lease_r) != lease:
        moved["lease"] = [lease]
    return moved


def _not_saved(branch, err):
    print(f"{branch} undo not saved", file=sys.stderr if err else sys.stdout)


def _slot_commit(command, moved):
    """Commit object holding (command, moved), or None when git could not write it."""
    shas = {sha for values in moved.values() for sha in values if sha}
    empty = _out("hash-object", "-w", "-t", "tree", os.devnull)
    parents = [arg for sha in sorted(shas) for arg in ("-p", sha)]
    lines = [
        " ".join([name, *(sha or "-" for sha in values)]) for name, values in moved.items()
    ]
    return empty and _out(
        "-c",
        "user.name=wl",
        "-c",
        "user.email=wl",
        "commit-tree",
        "--no-gpg-sign",
        *parents,
        "-m",
        "\n".join([command, *lines]),
        empty,
    )


def write_slot(branch, command, moved, old_slot, *, err=False):
    """Make (command, moved) the slot of branch over old_slot. Says so when it cannot."""
    found = _slot_commit(command, moved)
    if not (found and update_refs(_ref_step(_slot_ref(branch), found, old_slot))):
        _not_saved(branch, err)


def put_undo(branch, new_lease, old_lease, moved, old_slot):
    """Commit new_lease over old_lease and the undo slot (undo, moved) over old_slot in one
    transaction: True if the lease was put back. Says when only the slot could not be built."""
    found = _slot_commit("undo", moved)
    steps = [_ref_step(_lease_ref(branch), new_lease, old_lease)]
    if found:
        steps.append(_ref_step(_slot_ref(branch), found, old_slot))
    if not update_refs(*steps):
        return False
    if not found:
        _not_saved(branch, False)
    return True


def slot(sha):
    """(command, moved) of the slot commit sha, moved giving each ref it holds its shas, None
    for none."""
    command, *lines = read("log", "-1", "--format=%B", sha).strip().splitlines()
    moved = {}
    for line in lines:
        name, *shas = line.split()
        moved[name] = [None if sha == "-" else sha for sha in shas]
    return command, moved
