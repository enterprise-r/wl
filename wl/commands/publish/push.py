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
    workline.warn_dirty()
    if not workline.has_commits():
        print("-")
        return 0
    remote = git.rev_parse(f"refs/remotes/origin/{b}")
    if remote and remote == git.rev_parse("HEAD"):
        git.save_lease(b)
        print("-")
        return 0

    if remote and not git.is_ancestor(remote, "HEAD"):
        if refusal := git.lease_refusal(b, remote):
            print("\n".join(refusal))
            return 1
        if not opts.apply:
            log_lines("--format=origin %s", f"HEAD..{remote}")
            log_lines("--format=local %s", f"{remote}..HEAD")
            done(f"{b} pushed", opts.apply)
            # Rewritten without --apply: nothing pushed.
            return 1
        if not workline.push_lease(b, remote):
            return 1
    elif not workline.push(b):
        return 1

    if not git.do("branch", "--quiet", f"--set-upstream-to=origin/{b}"):  # pragma: no cover
        return 1
    git.save_lease(b)
    print(f"{b} pushed")
    return 0
