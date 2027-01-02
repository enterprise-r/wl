"""refs: workline commit tag grammar, commit-msg hook, and rebase todo rewriter.

Kept self-contained (standard library only) so wl ready can write SOURCE to a temporary file
and pass it to git rebase -i even while rebasing wl's own checkout."""

import re
import subprocess
import sys
from pathlib import Path

NAME = re.compile(r"[a-z0-9][a-z0-9._-]*")
TAG = re.compile(rf" \[({NAME.pattern})((?: #\d+)*)\]\s*$")
ISSUES = re.compile(r" \[(#\d+(?: #\d+)*)\]\s*$")
EXEMPT = ("fixup!", "squash!", "amend!")
STANDALONE = ("fix", "bonus")
MECHANICAL = "Mechanical"
SOURCE = Path(__file__).read_text(encoding="utf-8")


def tag(subject):
    """The workline subject's tag name, or None. The tag is [<name> #N ...] after a space;
    brackets holding anything else, or with no space before them, are text."""
    m = TAG.search(subject)
    return m.group(1) if m else None


def parse(subject):
    """Split a commit subject into (text, fixup, tag, issues, workline).

    A leading fixup!/squash!/amend! prefix and a trailing [<name> #N ...] tag are stripped from
    text. Standalone tags (fix, bonus) set tag without workline."""
    fixup = None
    text = subject
    for prefix in EXEMPT:
        if text.startswith(prefix + " "):
            fixup = prefix
            text = text[len(prefix) + 1 :]
            break
    m = TAG.search(text)
    if m:
        name = m.group(1)
        issues = m.group(2).split()
        text = text[: m.start()]
    else:
        name, issues = None, []
    wl = name if name and name not in STANDALONE else None
    return text, fixup, name, issues, wl


def tagged(subject, branch):
    """subject ending with the workline's tag: the issues it ends with, [#N ...], put after the
    name, or the tag appended; kept when it has a workline tag or is a fixup."""
    if not subject.strip() or subject.startswith(EXEMPT) or tag(subject):
        return subject
    if m := ISSUES.search(subject):
        return f"{subject[: m.start()]} [{branch} {m.group(1)}]"
    return f"{subject.rstrip()} [{branch}]"


def todo(lines):
    """A rebase todo with each pick of a subject with no workline tag made a reword, except one
    whose message an amend! replaces; and each amend! fold through the editor too. The todo may
    be git's or the workline's log, its amend! picks unfolded."""
    empty = r"(?: [\x01#] empty)?"
    amended = {
        m.group(1)
        for line in lines
        if (m := re.match(rf"(?:pick|fixup -C) \S+ (?:# )?amend! (.*?){empty}$", line))
    }
    out = []
    for line in lines:
        m = re.match(rf"pick \S+ (?:# )?(.*?){empty}$", line)
        if (
            m
            and not m.group(1).startswith(EXEMPT)
            and m.group(1) not in amended
            and not tag(m.group(1))
        ):
            line = "reword" + line[len("pick") :]
        elif line.startswith("fixup -C "):  # pragma: no cover, run as ready's rebase editor
            line = "fixup -c " + line[len("fixup -C ") :]
        out.append(line)
    return out


def signed(lines, step, unsigned):  # pragma: no cover, run as ready's rebase editor
    """A rebase todo running step, which signs HEAD, after the first pick of a commit in
    unsigned. None is needed once a line rewrites its commit: every later one is replayed, and
    so signed. Commits before it stay as they are."""
    for i, line in enumerate(lines):
        if not line.startswith("pick "):
            break
        rewritten = i + 1 < len(lines) and lines[i + 1].startswith(("fixup ", "squash "))
        if not rewritten and any(sha.startswith(line.split()[1]) for sha in unsigned):
            return [*lines[: i + 1], f"exec {step}", *lines[i + 1 :]]
    return lines


def _git(*args):
    """What git prints, "" when it exits 1 for none. Any other exit ends wl under its error."""
    p = subprocess.run(["git", *args], check=False, capture_output=True, text=True)
    if p.returncode not in (0, 1):
        raise SystemExit(p.stderr.strip())
    return p.stdout.strip() if p.returncode == 0 else ""


def workline():
    """The branch being committed to, or rebased, when it is a workline: not main, and a
    lowercase name with no /, as a tag's name is. Else None."""
    head = _git("symbolic-ref", "-q", "HEAD")
    if not head:
        gitdir = _git("rev-parse", "--git-dir")
        for d in ("rebase-merge", "rebase-apply"):
            try:
                head = Path(gitdir, d, "head-name").read_text(encoding="utf-8").strip()
                break
            except OSError:
                pass
    branch = head.removeprefix("refs/heads/")
    return branch if branch != head and branch != "main" and NAME.fullmatch(branch) else None


def subject_at(lines):
    """The index of the subject: the first line neither blank nor a comment."""
    comment = _git("config", "core.commentChar")
    comment = comment if len(comment) == 1 else "#"
    return next(
        (i for i, line in enumerate(lines) if line.strip() and not line.startswith(comment)),
        None,
    )


def commit_msg(path, branch=None):
    """Tag the commit message file at path when on a workline and not merging."""
    branch = branch or workline()
    if not branch or _git("rev-parse", "-q", "--verify", "MERGE_HEAD"):
        return 0
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    i = subject_at(lines)
    if i is not None:
        lines[i] = tagged(lines[i], branch)
        Path(path).write_text("\n".join(lines), encoding="utf-8")
    return 0


def rewrite_todo(step, unsigned, path):  # pragma: no cover, run as ready's rebase editor
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    Path(path).write_text("\n".join(signed(todo(lines), step, unsigned)), encoding="utf-8")
    return 0


def main(argv=None):  # pragma: no cover, run as ready's rebase editor
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) >= 3 and argv[0] == "todo":
        return rewrite_todo(argv[1], argv[2:-1], argv[-1])
    if len(argv) in (2, 3) and argv[0] == "commit-msg":
        return commit_msg(argv[-1], argv[1] if len(argv) == 3 else None)
    print(
        "usage: refs commit-msg [branch] <file>\n       refs todo <step> [<unsigned>...] <file>",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":  # pragma: no cover, run as ready's rebase editor
    raise SystemExit(main())
