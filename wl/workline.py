"""The checked-out workline: its branch, and rebasing it."""

from . import git

# What %G? prints for a good signature, its signer trusted or not.
SIGNED = ("G", "U")


def current():
    """Return (branch, None) for a checked-out workline, or (None, exit_code) once said why."""
    branch = git.head_branch()
    if not branch:
        print("detached")
        return None, 1
    if branch == "main":
        print("-")
        return None, 0
    return branch, None


def rebase(branch, *args):
    """Rebase as args say. On conflicts abort, say so and return False."""
    if git.ok("rebase", "--quiet", *args):
        return True
    git.run("rebase", "--abort")
    print(f"{branch} conflicts, rebase by hand")
    return False
