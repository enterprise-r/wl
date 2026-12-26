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
    if not git.has_branch(b):
        print("-")
        return 0
    local_ref, remote_ref = git.head_ref(b), git.remote_ref(b)
    remote = git.rev_parse(remote_ref)
    origin_main = git.rev_parse(git.ORIGIN_MAIN)
    if opts.onto == "branch":
        if not remote:
            print(f"no origin/{b}")
            return 1
    elif not origin_main:
        print("no origin/main")
        return 1

    onto_remote = bool(remote and not git.is_ancestor(remote, local_ref))
    # The commits of main the branch lacks once on origin/<w>: the replay leaves main's out.
    onto_main = opts.onto != "branch" and bool(
        git.stdout(
            "rev-list", "-1", origin_main, "--not", remote if onto_remote else local_ref
        )
    )
    if not onto_remote and not onto_main:
        print("-")
        return 0

    behind, base = False, None
    if onto_remote:
        behind = git.is_ancestor(local_ref, remote)
        base = local_ref if behind else git.own_base(b, remote)
        if not base:
            print(f"{b} shares no history with origin/{b}")
            return 1

    if opts.apply:
        git.wipe(opts.bin)
        if not git.tracked_clean():
            print("dirty")
            return 1
    if onto_remote and not _replay_onto_remote(b, remote, behind, base, opts.apply):
        return 1
    if onto_main:
        if opts.apply and not workline.rebase(b, origin_main):
            return 1
        done(f"{b} rebased onto origin/main", opts.apply)
    return 0


def _replay_onto_remote(b, remote, behind, base, apply):
    """Fast-forward b to origin/<w>, or rebase it there when diverged, and save the lease. List
    the commits unless apply. Returns False when git could not."""
    if not apply:
        log_lines("--format=origin %h %s", f"{base}..{remote}")
        log_lines("--format=local %h %s", f"{base}..{git.head_ref(b)}")
    elif behind:
        if not git.fast_forward(remote):
            print(f"{b} blocked")
            return False
    elif not workline.rebase(b, "--onto", remote, base):
        return False
    if apply:
        git.save_lease(b)
    done(f"{b} up" if behind else f"{b} rebased onto origin/{b}", apply)
    return True
