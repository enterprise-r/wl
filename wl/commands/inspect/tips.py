"""tips: commit of the checkout, for treeat, marked dirty or unpushed."""

from ... import git

OPTS = set()


def run(_opts):
    tip = git.rev_parse("HEAD", "--short=10")
    if not tip:
        print("no HEAD")
        return 1
    line = tip
    b = git.head_branch()
    if b and b != "main":
        base = git.stdout("merge-base", "origin/main", "HEAD")
        if base:
            line = f"{git.stdout('rev-parse', '--short=10', base)}..{tip}"
    if git.stdout("status", "--porcelain", strip=False):
        line += " dirty"
    if not git.stdout("branch", "-r", "--contains", "HEAD"):
        line += " unpushed"
    print(line)
    return 0
