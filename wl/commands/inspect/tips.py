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
        base = git.merge_base(git.ORIGIN_MAIN)
        if base:
            line = f"{git.rev_parse(base, '--short=10')}..{tip}"
    if git.dirty():
        line += " dirty"
    if not git.read("branch", "-r", "--contains", "HEAD"):
        line += " unpushed"
    print(line)
    return 0
