"""push: push to origin, with lease when rewritten."""

from ... import git, workline
from ...output import done, log_lines

OPTS = {"--apply"}


def run(opts):
    b, rc = workline.current()
    if rc is not None:
        return rc
    if not workline.fetch("origin"):
        return 1
    if not git.has_ref(git.ORIGIN_MAIN):
        print("no origin/main")
        return 1
    workline.warn_dirty()
    head = git.rev_parse(git.head_ref(b))
    if not head or not workline.has_commits(head):
        print("-")
        return 0
    remote = git.rev_parse(git.remote_ref(b))
    if remote == head:
        git.save_lease(b)
        print("-")
        return 0

    if remote and not git.is_ancestor(remote, head):
        if refusal := git.lease_refusal(b, remote, head):
            print("\n".join(refusal))
            return 1
        if not opts.apply:
            log_lines("--format=origin %s", f"{head}..{remote}")
            log_lines("--format=local %s", f"{remote}..{head}")
            done(f"{b} pushed", opts.apply)
            # Rewritten without --apply: nothing pushed.
            return 1
        if not workline.push_lease(b, remote, head):
            return 1
    elif workline.push(f"{head}:{git.head_ref(b)}"):
        git.pushed(b, remote)
    else:
        return 1

    if not git.do(
        "branch", "--quiet", f"--set-upstream-to={git.remote_ref(b)}", b
    ):  # pragma: no cover
        return 1
    git.save_lease(b)
    print(f"{b} pushed")
    return 0
