"""fixup, amend and squash: commit a fixup!, amend! or squash! of a workline commit."""

from ... import git, refs, workline
from ...output import git_raw


class Move:
    """A command committing what `ready` folds into a commit of the workline, its target."""

    OPTS = frozenset()
    TARGET = "[<target>]"

    def __init__(self, doc, option, staged):
        self.__doc__, self.option, self.staged = doc, option, staged

    def run(self, opts):
        if git.head_branch() == "main":
            print("on main")
            return 1
        b, rc = workline.current()
        if rc is not None:
            return rc
        if not git.has_ref(git.ORIGIN_MAIN):
            print("no origin/main")
            return 1
        if not git.has_ref("HEAD"):
            print("no HEAD")
            return 1
        sha = _target(b, opts.target)
        if not sha:
            return 1
        if self.staged and git.ok("diff", "--cached", "--quiet"):
            print("nothing staged")
            return 1
        if git_raw("commit", "--quiet", self.option + sha) != 0:
            print("not committed")
            return 1
        print(git.read("log", "-1", "--format=%h %s").strip())
        return 0


FIXUP = Move(
    "fixup: commit the staged changes as a fixup! of a workline commit", "--fixup=", True
)
AMEND = Move(
    "amend: reword a workline commit with an amend!, and any staged changes",
    "--fixup=amend:",
    False,
)
SQUASH = Move(
    "squash: commit the staged changes as a squash! of a workline commit", "--squash=", True
)


def _target(b, given):
    """The SHA of the commit over origin/main that given names by a prefix, alone or leading a
    line of the list; without given, of the one commit there, a repeated subject counting once.
    None once said why not."""
    log = git.read("log", "--reverse", "--format=%H %h %s", f"{git.ORIGIN_MAIN}..HEAD")
    commits = [line.split(" ", 2) for line in log.splitlines()]
    firsts = {}
    for c in commits:
        if not c[2].startswith(refs.EXEMPT):
            firsts.setdefault(c[2], c)
    prefix = "".join(given.split()[:1]).lower()
    if not prefix:
        if len(firsts) == 1:
            return next(iter(firsts.values()))[0]
        _list(firsts.values())
        if not firsts:
            print(f"{b} has no commits to target")
        return None
    found = [c for c in commits if c[0].startswith(prefix)]
    if not found:
        print(f"{prefix} not in origin/main..{b}")
        return None
    if len(found) > 1:
        _list(found)
        print(f"{prefix} ambiguous")
        return None
    sha, _, subject = found[0]
    if subject.startswith(refs.EXEMPT):
        print(f"{prefix} folds into another commit")
        return None
    if firsts[subject][0] != sha:
        print(f"{prefix} shares its subject with earlier {firsts[subject][1]}")
        return None
    return sha


def _list(commits):
    """Print commits as lines that are safe to run whole: the subject as a shell comment."""
    for _, short, subject in commits:
        print(f"{short}  # {subject}")
