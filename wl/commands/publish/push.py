"""push: push to origin, with lease when rewritten."""

from ... import git, workline
from ...output import done, log_replaced

OPTS = {"--apply", "--upstream"}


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
    if not opts.upstream and workline.unsigned(head, remote):
        print(f"{b} unsigned, sign it")
        return 1

    if remote and not git.is_ancestor(remote, head):
        if refusal := git.lease_refusal(b, remote, head):
            print("\n".join(refusal))
            return 1
        if not opts.apply:
            log_replaced(remote, head)
            done(f"{b} pushed", opts.apply)
            # Rewritten without --apply: nothing pushed.
            return 1
        if not workline.push_lease(b, remote, head):
            return 1
    elif workline.push(f"{head}:{git.head_ref(b)}"):
        git.pushed(b, remote)
    else:
        return 1

    # Pushed already: a failure to track it must not lose the lease, which the next push needs.
    tracked = git.track(b)
    workline.save_pushed(b)
    print(f"{b} pushed")
    return 0 if tracked else 1
