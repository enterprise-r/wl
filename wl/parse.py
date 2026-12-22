"""Parsers of git's machine-readable output, into the values --json prints."""

from . import refs

COMMIT_FORMAT = f"--format=%x01%h%x00%s%x00%(trailers:key={refs.MECHANICAL},unfold)"
LOG_FORMAT = "--format=%x01%h%x00%s%x00%(trailers:only,unfold)"
HISTORY_FORMAT = f"--format=%x01%h%x00%ct%x00%s%x00%(trailers:key={refs.MECHANICAL},unfold)"


def _commit(sha, subject, mechanical, **extra):
    text, fixup, tag, issues, workline = refs.parse(subject)
    return {
        "sha": sha,
        "subject": text,
        "fixup": fixup,
        "tag": tag,
        "issues": issues,
        "workline": workline,
        "mechanical": mechanical,
        **extra,
    }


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
    """Parse `git log` in COMMIT_FORMAT into commit objects."""
    out = []
    for record in raw.split("\x01")[1:]:
        sha, subject, mechanical = record.rstrip("\n").split("\x00", 2)
        out.append(_commit(sha, subject, bool(mechanical.strip())))
    return out


def full_commits(raw):
    """Parse `git log -z --no-renames --name-only` in LOG_FORMAT into commit objects with
    trailers and files."""
    out = []
    for record in raw.split("\x01")[1:]:
        sha, subject, trailer_lines, *paths = record.split("\x00")
        trailers = {}
        for line in trailer_lines.split("\n"):
            key, sep, value = line.partition(": ")
            if sep:
                trailers.setdefault(key, []).append(value)
        files = [path.lstrip("\n") for path in paths if path.strip("\n")]
        mech = any(k.lower() == refs.MECHANICAL.lower() for k in trailers)
        out.append(_commit(sha, subject, mech, trailers=trailers, files=files))
    return out


def history_commits(raw):
    """Parse `git log -z --name-only` in HISTORY_FORMAT into commit objects with time and
    files."""
    out = []
    for record in raw.split("\x01")[1:]:
        sha, stamp, subject, mechanical, *paths = record.split("\x00")
        files = [path.lstrip("\n") for path in paths if path.strip("\n")]
        out.append(
            _commit(sha, subject, bool(mechanical.strip()), time=int(stamp), files=files)
        )
    return out
