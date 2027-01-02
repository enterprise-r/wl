"""The checked-out workline and its origin, read once for a command to decide on."""

import functools

from . import gh, git, output, refs, workline
from .plan import Plan, Refusal


class Snapshot:
    """Workline branch at tip, origin/main at main, and origin/<branch> at remote, None when
    absent. The rest is read when a decision asks for it."""

    def __init__(self, branch, tip, main):
        self.branch, self.tip, self.main = branch, tip, main
        self.remote = git.rev_parse(git.remote_ref(branch))

    def off_main(self):
        """Why tip is not on the latest main known, or None."""
        if gh.FORK and not git.on_main(gh.FORK["main"]):
            return f"origin/main behind {gh.FORK['parent']}'s main, up it"
        if not git.is_ancestor(self.main, self.tip):
            return f"{self.branch} not on origin/main, rebase it"
        return None

    def has_merges(self):
        return bool(git.read("rev-list", "--merges", "-1", f"{self.main}..{self.tip}"))

    def has_remote(self):
        """True when tip contains origin/<branch>."""
        return git.is_ancestor(self.remote, self.tip)

    def unsigned(self, known=None):
        return workline.unsigned(self.tip, known)

    def sign_first(self, known=None):
        """Why tip may not be published, a commit not in known being unsigned, or None."""
        return f"{self.branch} unsigned, sign it" if self.unsigned(known) else None

    def fixups(self):
        return workline.fixups(self.tip)

    def untagged(self):
        return workline.untagged(self.tip)

    def unsigned_lines(self, unsigned):
        """List `sign <sha> <subject>` of the commits unsigned, but those to fold."""
        log = git.read("log", "--no-walk=unsorted", "--format=%h %s", *unsigned)
        return [
            f"sign {line}"
            for line in log.splitlines()
            if not line.partition(" ")[2].startswith(refs.EXEMPT)
        ]

    def lease_refusal(self):
        return git.lease_refusal(self.branch, self.remote, self.tip)

    def replaced(self):
        return output.replaced(self.remote, self.tip)

    @functools.cached_property
    def pr(self):
        """The open pull request, {} when there is none."""
        return gh.open_pr(self.branch, "number,url,isDraft")

    def pr_body(self, closes, replace):
        """The body of the pull request for tip, without the Closes lines it has when
        replace."""
        existing = gh.pr_body(str(self.pr["number"])) if self.pr and not replace else ""
        return gh.new_body(existing, closes, self.tip)


def read(local):
    """Fetch, unless local, and return (snapshot, None), or (None, decision) when there is
    nothing to decide on."""
    branch, decision = workline.checked_out()
    if decision:
        return None, decision
    if not local:
        git.need(git.fetch("origin"), "fetch failed")
    main = git.rev_parse(git.ORIGIN_MAIN)
    if not main:
        return None, Refusal("no origin/main")
    workline.warn_dirty()
    tip = git.rev_parse(git.head_ref(branch))
    if not tip or not workline.has_commits(tip):
        return None, Plan()
    return Snapshot(branch, tip, main), None
