"""rebase: replay onto origin/<w>, then origin/main; never pushes."""

from ... import git, workline
from ...output import done, log_lines

OPTS = {"--apply", "--onto", "--local"}


def run(opts):
    if not opts.local and not workline.fetch():
        return 1
    b, rc = workline.current()
    if rc is not None:
        return rc
    remote = f"origin/{b}" if git.has_ref(f"origin/{b}") else None
    if opts.onto == "branch":
        if not remote:
            print(f"no origin/{b}")
            return 0
    elif not git.has_ref("origin/main"):
        print("no origin/main")
        return 0

    onto_remote = remote and not git.is_ancestor(remote, b)
    # The commits of main the branch lacks once on origin/<w>: the replay leaves main's out.
    main_ahead = ("origin/main", "--not", remote if onto_remote else b)
    onto_main = opts.onto != "branch" and git.stdout("rev-list", "-1", *main_ahead)
    if not onto_remote and not onto_main:
        print("-")
        return 0

    if opts.apply:
        git.wipe(opts.bin)
        if not git.tracked_clean():
            print("dirty")
            return 1
    if onto_remote and not _replay_onto_remote(b, remote, opts.apply):
        return 1
    if onto_main:
        if opts.apply and not workline.rebase(b, "origin/main"):
            return 1
        done(f"{b} rebased onto origin/main", opts.apply)
    return 0


def _replay_onto_remote(b, remote, apply):
    """Fast-forward b to origin/<w>, or rebase it there when diverged, and save the lease. List
    the commits unless apply. Returns False when git could not."""
    behind = git.is_ancestor(b, remote)
    base = b if behind else git.own_base(b, remote)
    if not apply:
        log_lines("--format=origin %h %s", f"{base}..{remote}")
        log_lines("--format=local %h %s", f"{base}..{b}")
    elif behind:
        if not git.do("merge", "--quiet", "--ff-only", remote):
            print(f"{b} blocked")
            return False
    elif not workline.rebase(b, "--onto", remote, base):
        return False
    if apply:
        git.save_lease(b)
    done(f"{b} up" if behind else f"{b} rebased onto {remote}", apply)
    return True
