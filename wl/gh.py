"""GitHub CLI (gh) wrappers and pull-request state logic for wl."""

import datetime
import json
import re
import subprocess
import sys
import time

from . import git


def run(*args, env=None):
    """Run gh and return CompletedProcess."""
    return subprocess.run(
        ["gh", *args],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )


def hushed(*args, env=None):
    """Run gh, forwarding stderr without its hint and ✓ notices."""
    p = run(*args, env=env)
    in_hint = False
    for line in p.stderr.splitlines():
        if line.startswith("hint: if you need to wait for this pull request"):
            in_hint = True
            continue
        if in_hint and line.startswith(("    gh event listen", "  - ")):
            continue
        if line.startswith("✓ "):
            continue
        in_hint = False
        print(line, file=sys.stderr)
    return p


def prs(state, fields, *args):
    """List the repository's pull requests in state, leaving out those from forks. Returns None
    when gh failed."""
    fields += ",isCrossRepository"
    p = hushed("pr", "list", "--state", state, *args, "--json", fields, "-q", ".")
    if p.returncode != 0:
        return None
    try:
        found = json.loads(p.stdout.strip() or "[]")
    except ValueError:
        return None
    if not isinstance(found, list):
        return None
    return [pr for pr in found if not pr.get("isCrossRepository")]


def pr_body(number):
    """The body of a pull request, or None when gh failed."""
    p = hushed("pr", "view", number, "--json", "body", "-q", ".body")
    return p.stdout if p.returncode == 0 else None


def _parse_iso(ts):
    return datetime.datetime.fromisoformat(ts).timestamp()


def check_state(pr):
    """State of a pull request's checks from the latest run of each:
    {state, names} for failed/running/passed/waiting, or None for no checks."""
    rollup = pr.get("statusCheckRollup") or []
    if not rollup:
        updated = pr.get("updatedAt")
        if updated and (time.time() - _parse_iso(updated)) < 30:
            return {"state": "waiting", "names": []}
        return None

    runs = {}
    for item in rollup:
        key = (item.get("workflowName") or "", item.get("name") or item.get("context") or "")
        runs.setdefault(key, []).append(item)

    names = {"failed": [], "running": [], "passed": []}
    for key in sorted(runs):
        latest = max(runs[key], key=_recency)
        names[_outcome(latest)].append(latest.get("name") or latest.get("context"))
    for state in ("failed", "running"):
        if names[state]:
            return {"state": state, "names": names[state]}
    return {"state": "passed", "names": []}


def _recency(item):
    """Orders the runs of a check: one not completed is the latest, then by start."""
    return _status(item) != "COMPLETED", item.get("startedAt") or ""


def _status(item):
    # A commit status has only a state, and is complete.
    return item.get("status") or "COMPLETED"


def _outcome(item):
    state = item.get("state")
    if _status(item) != "COMPLETED" or state in ("PENDING", "EXPECTED"):
        return "running"
    if (item.get("conclusion") or state) in ("SUCCESS", "NEUTRAL", "SKIPPED"):
        return "passed"
    return "failed"


def check_words(state):
    """Human-readable summary of a check_state dict or None."""
    if state is None:
        return "no checks"
    s = state["state"]
    if s == "waiting":
        return "no checks yet"
    if s == "passed":
        return "checks passed"
    return f"checks {s}: {', '.join(state['names'])}"


def opinions(pr):
    """Each reviewer's latest non-dismissed opinion (APPROVED or CHANGES_REQUESTED)."""
    by_author = {}
    for rev in pr.get("reviews") or []:
        if rev.get("state") not in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            continue
        author = (rev.get("author") or {}).get("login") or ""
        by_author.setdefault(author, []).append(rev)
    out = []
    for author in sorted(by_author):
        latest = max(by_author[author], key=lambda r: r.get("submittedAt") or "")
        if latest.get("state") != "DISMISSED":
            out.append(latest)
    return out


def review_state(pr):
    """Lowercase review decision, or derived from opinions, or None."""
    decision = pr.get("reviewDecision") or ""
    if not decision:
        ops = opinions(pr)
        if any(r.get("state") == "CHANGES_REQUESTED" for r in ops):
            decision = "CHANGES_REQUESTED"
        elif ops:
            decision = "APPROVED"
        else:
            return None
    return decision.lower().replace("_", " ")


def reviewed_oid(pr):
    """Commit OID of the latest opinion review, or None."""
    ops = opinions(pr)
    if not ops:
        return None
    latest = max(ops, key=lambda r: r.get("submittedAt") or "")
    return (latest.get("commit") or {}).get("oid")


def closes_list(pr):
    """List of issues closed by the PR as owner/repo#number."""
    out = []
    for ref in pr.get("closingIssuesReferences") or []:
        repo = ref.get("repository") or {}
        owner = (repo.get("owner") or {}).get("login") or ""
        name = repo.get("name") or ""
        out.append(f"{owner}/{name}#{ref['number']}")
    return out


def pr_states(branch):
    """State of each open pull request of branch, or None when gh failed."""
    fields = (
        "number,url,headRefOid,isDraft,statusCheckRollup,updatedAt,"
        "reviewDecision,reviews,closingIssuesReferences"
    )
    found = prs("open", fields, "--head", branch)
    if found is None:
        return None
    return [
        {
            "number": pr["number"],
            "url": pr["url"],
            "head": pr.get("headRefOid") or "",
            "draft": bool(pr.get("isDraft")),
            "checks": check_state(pr),
            "review": review_state(pr),
            "reviewed": reviewed_oid(pr),
            "closes": closes_list(pr),
        }
        for pr in found
    ]


def open_pr(branch, fields):
    """The fields of the open pull request of branch, {} when there is none, or None when gh
    failed."""
    found = prs("open", fields, "--head", branch)
    return None if found is None else next(iter(found), {})


def new_body(existing, issues):
    """Build a pull request body: the commit subjects over origin/main, then a Closes line for
    each issue, those of the existing body first."""
    commits = git.stdout("log", "--reverse", "--format=- %s", "origin/main..HEAD")
    kept = [
        line for line in existing.splitlines() if re.match(r"closes[: ]", line, re.IGNORECASE)
    ]
    added = [f"Closes {issue if '#' in issue else f'#{issue}'}" for issue in issues]
    closes = {}
    for line in kept + added:
        issue = line.partition(" ")[2].lstrip(":").lstrip(" ")
        closes.setdefault(issue, line)
    return "\n".join(filter(None, [commits, *closes.values()]))
