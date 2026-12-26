"""Git operations for wl: running git, refs, the working tree, and the lease of a rewrite."""

import os
import subprocess


def run(*args, stderr=None):
    """Run a git command and return CompletedProcess, letting its errors through."""
    return subprocess.run(
        ["git", *args], check=False, stdout=subprocess.PIPE, stderr=stderr, text=True
    )


def stdout(*args, strip=True):
    """Return stdout of git command if it succeeds, else None. Its errors are dropped."""
    p = run(*args, stderr=subprocess.DEVNULL)
    if p.returncode != 0:
        return None
    return p.stdout.strip() if strip else p.stdout


def ok(*args):
    """Ask git a question: True if it exits 0. Its errors are dropped."""
    return run(*args, stderr=subprocess.DEVNULL).returncode == 0


def do(*args):
    """Have git act: True if it exits 0, else its errors are on stderr. A hook may fail
    without a word: the caller of a command that runs hooks says what failed."""
    return run(*args).returncode == 0


def fast_forward(target):
    """Fast-forward the current branch to target: True if it did, else git's error is on
    stderr, without its advice on diverged branches."""
    return do("-c", "advice.diverging=false", "merge", "--quiet", "--ff-only", target)


FETCH = ("fetch", "--prune", "--quiet", "--no-auto-maintenance")


def fetch(*args):
    return do(*FETCH, *args)


def on_origin(branch):
    """Ask origin whether it has branch, or None when it cannot be reached."""
    p = run("ls-remote", "--exit-code", "origin", f"refs/heads/{branch}")
    return {0: True, 2: False}.get(p.returncode)


def head_branch():
    """Return current branch short name, or None if detached."""
    return stdout("symbolic-ref", "--quiet", "--short", "HEAD")


def has_ref(ref):
    return ok("rev-parse", "--verify", "--quiet", ref)


def has_branch(branch):
    """Return True if branch exists locally."""
    return ok("show-ref", "--verify", "--quiet", f"refs/heads/{branch}")


def upstream_gone(branch):
    """True when branch tracks an upstream whose ref is gone."""
    upstream = stdout("for-each-ref", "--format=%(upstream)", f"refs/heads/{branch}")
    return bool(upstream) and not has_ref(upstream)


def rev_parse(ref, *extra):
    return stdout("rev-parse", "--verify", "--quiet", *extra, ref)


def has_workflows(commit):
    """True when the tree of commit has GitHub workflows."""
    return bool(stdout("ls-tree", "--full-tree", "--name-only", commit, ".github/workflows/"))


def is_ancestor(anc, desc):
    return ok("merge-base", "--is-ancestor", anc, desc)


def landed(commit, merged_shas=()):
    """True when origin/main contains commit, merging it into origin/main changes nothing,
    or its SHA is in merged_shas."""
    if is_ancestor(commit, "origin/main"):
        return True
    merge = stdout("merge-tree", "--write-tree", "origin/main", commit)
    main_tree = stdout("rev-parse", "origin/main^{tree}")
    if merge and main_tree and merge.splitlines()[0] == main_tree:
        return True
    return bool(merged_shas) and rev_parse(commit) in merged_shas


def patch_id(commit):
    """The stable patch-id of what commit changes over origin/main."""
    diff = subprocess.run(
        ["git", "diff", "--no-color", "--no-ext-diff", f"origin/main...{commit}"],
        check=False,
        capture_output=True,
    )
    patch = subprocess.run(
        ["git", "patch-id", "--stable"],
        input=diff.stdout,
        check=False,
        capture_output=True,
    )
    return patch.stdout.decode("utf-8", errors="replace").strip().partition(" ")[0]


def tracked_clean():
    return stdout("status", "--porcelain", "--untracked-files=no", strip=False) == ""


def dirty():
    """Return True if the working tree has uncommitted or untracked changes."""
    return bool(stdout("status", "--porcelain", strip=False))


def wipe(enabled):
    """Reset working tree and clean untracked files when enabled (BIN=1)."""
    if enabled:
        run("reset", "--quiet", "--hard", "HEAD")
        run("clean", "-fdq")


# The lease: origin/<branch> as last taken into <branch>. A forced push replaces nothing newer.


def _lease_ref(branch):
    return f"refs/wl/lease/{branch}"


def save_lease(branch):
    """Save origin/<branch> as the lease when <branch> contains it."""
    remote = rev_parse(f"refs/remotes/origin/{branch}")
    if remote and is_ancestor(remote, branch):
        run("update-ref", _lease_ref(branch), remote)


def drop_lease(branch):
    ok("update-ref", "-d", _lease_ref(branch))


def lease_refusal(branch, remote):
    """The lines saying why origin/<branch>, at remote, may not be replaced; none when it is
    the saved lease or in <branch>."""
    if is_ancestor(remote, branch):
        return []
    saved = rev_parse(_lease_ref(branch))
    if saved == remote:
        return []
    log = stdout("log", "--reverse", "--format=origin %h %s", f"{branch}..{remote}") or ""
    why = "moved on origin since up" if saved else "never up"
    return [*log.splitlines(), f"{branch} {why}, rebase it"]


def push_lease(branch, sha, commit=None):
    """Force-push branch, or commit as branch, over origin at sha with lease and update the
    saved lease."""
    ref = f"{commit}:refs/heads/{branch}" if commit else branch
    if not do("push", "--quiet", f"--force-with-lease={branch}:{sha}", "origin", ref):
        return False
    save_lease(branch)
    return True


def own_base(branch, remote):
    """Where local commits of branch start: the lease when branch contains it, else fork point,
    and never before its merge-base with origin/main."""
    saved = rev_parse(_lease_ref(branch))
    if saved and is_ancestor(saved, branch):
        base = saved
    else:
        base = stdout("merge-base", "--fork-point", remote, branch) or stdout(
            "merge-base", remote, branch
        )
    main = stdout("merge-base", "origin/main", branch)
    return main if main and is_ancestor(base, main) else base


def unpush(branch):
    """Delete origin/<branch>. Returns (ok, line): ok is False only when origin refused for a
    reason other than branch protection (GH013, GH006). line says why it is still there, empty
    when it is gone, also when another deleted it first, as GitHub does on merge. Git speaks
    English, its reasons read by prefix."""
    p = subprocess.run(
        ["git", "push", "origin", "--delete", branch],
        env={**os.environ, "LC_ALL": "C"},
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if p.returncode == 0 or on_origin(branch) is False:
        return True, ""
    if "GH013" in p.stdout or "GH006" in p.stdout:
        return True, f"kept origin/{branch} (protected)"
    lines = [line.strip() for line in p.stdout.splitlines()] or [""]
    reasons = [line for line in lines if line.startswith(("!", "error:", "fatal:"))]
    return False, f"origin/{branch} not deleted: {reasons[0] if reasons else lines[-1]}"
