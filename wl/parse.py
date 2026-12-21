"""Parsers of git's machine-readable output, into the values --json prints."""

LOG_FORMAT = "--format=%x01%h%x00%s%x00%(trailers:only,unfold)"


def _fields(raw):
    """The NUL-terminated fields of -z output."""
    return raw.split("\x00")[:-1]


def name_status(raw):
    """Parse `git diff --name-status -z` into {path: single_letter}."""
    out = {}
    fields = iter(_fields(raw))
    for field in fields:
        code = field[:1]
        path = next(fields)
        if code in ("R", "C"):  # the old path comes first
            path = next(fields)
        out[path] = code
    return out


def porcelain(raw):
    """Parse `git status --porcelain -z` into [{path, code, from?}]."""
    out = []
    fields = iter(_fields(raw))
    for field in fields:
        code = field[:2]
        item = {"path": field[3:], "code": code}
        if "R" in code or "C" in code:
            item["from"] = next(fields)
        out.append(item)
    return out


def numstat(raw):
    """Parse `git diff --numstat -z --no-renames` into [{path, add, del}], the counts of a
    binary file None."""
    out = []
    for field in _fields(raw):
        added, deleted, path = field.split("\t", 2)
        out.append({"path": path, "add": _count(added), "del": _count(deleted)})
    return out


def _count(text):
    return int(text) if text.isdigit() else None


def commits(raw):
    """Parse `git log --format="%h %s"` into [{sha, subject}]."""
    out = []
    for line in raw.splitlines():
        sha, _, subject = line.partition(" ")
        out.append({"sha": sha, "subject": subject})
    return out


def full_commits(raw):
    """Parse `git log -z --no-renames --name-only` in LOG_FORMAT into
    [{sha, subject, trailers, files}]."""
    out = []
    for record in raw.split("\x01")[1:]:
        sha, subject, trailer_lines, *paths = record.split("\x00")
        trailers = {}
        for line in trailer_lines.split("\n"):
            key, sep, value = line.partition(": ")
            if sep:
                trailers.setdefault(key, []).append(value)
        files = [path.lstrip("\n") for path in paths if path.strip("\n")]
        out.append({"sha": sha, "subject": subject, "trailers": trailers, "files": files})
    return out
