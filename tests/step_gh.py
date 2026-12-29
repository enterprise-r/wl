#!/usr/bin/env python3
"""A gh for pull request 5 of w, which follows origin's w as GitHub does.

- Each head it reports on a ready pull request gets checks, and is added to bin/checked. They
  fail where the subject says "breaks", are skipped where it says "idle", and do not run where
  it says "skips".
- The checks of a commit in bin/running are in progress, until pr checks --watch.
- It is a draft while bin/ready is missing; pr ready makes it, pr ready --undo removes it.
- With bin/none there is no pull request until pr create opens it, ready for review without
  --draft, and prints its URL; with no commit of origin's w over main, it refuses, as GitHub
  does.
- api graphql gives the checks of each commit the query asks for, from bin/checked.
- pr view prints bin/body. pr edit replaces it and appends one JSON object to bin/edits: the
  origin commit it saw, and the body.
- FAILS, as "<call> <n>", fails the nth call that starts with call; HEADLESS, as "<n>", makes
  the nth pr list report no head.

Each call is recorded in bin/calls, up to its fourth argument.
"""

import json
import os
import re
import subprocess
import sys

BIN = os.path.dirname(os.path.abspath(__file__))
ORIGIN = os.path.join(BIN, "..", "origin")
CHECKED = os.path.join(BIN, "checked")
READY = os.path.join(BIN, "ready")
RUNNING = os.path.join(BIN, "running")
NONE = os.path.join(BIN, "none")


def git(*args):
    p = subprocess.run(
        ["git", "--git-dir", ORIGIN, *args], check=False, capture_output=True, text=True
    )
    return p.stdout.strip()


def listed(path):
    """The commits listed in the file at path, none when it is missing."""
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return f.read().split()


def runs(sha):
    subject = git("log", "-1", "--format=%s", sha)
    if sha not in listed(CHECKED) or "skips" in subject:
        return []
    run = {"__typename": "CheckRun", "name": "test", "startedAt": "2026-01-01T00:00:00Z"}
    if sha in listed(RUNNING):
        return [{**run, "status": "IN_PROGRESS", "conclusion": None}]
    conclusion = (
        "FAILURE" if "breaks" in subject else "SKIPPED" if "idle" in subject else "SUCCESS"
    )
    return [{**run, "status": "COMPLETED", "conclusion": conclusion}]


def pr_list(headless):
    if os.path.exists(NONE):
        return []
    head = git("rev-parse", "refs/heads/w")
    if os.path.exists(READY) and listed(CHECKED)[-1:] != [head]:
        with open(CHECKED, "a") as f:
            f.write(head + "\n")
    pr = {
        "number": 5,
        "url": "u",
        "isDraft": not os.path.exists(READY),
        "isCrossRepository": False,
        "headRefOid": "" if headless else head,
        "updatedAt": "2026-01-01T00:00:00Z",
        "reviews": [],
        "reviewDecision": "",
        "closingIssuesReferences": [],
        "statusCheckRollup": [{**r, "workflowName": "Test"} for r in runs(head)],
    }
    return [pr]


def graphql(query):
    """The repository of the answer, as --jq .data.repository gives it."""
    suite = {"workflowRun": {"workflow": {"name": "Test"}}}
    shas = re.findall(r'object\(oid: "([0-9a-f]+)"\)', query)
    return {
        f"c{i}": {"statusCheckRollup": {"contexts": {"nodes": nodes}}} if nodes else None
        for i, sha in enumerate(shas)
        for nodes in [[{**r, "checkSuite": suite} for r in runs(sha)]]
    }


def nth(prefix):
    """How many calls so far start with prefix, this one included."""
    with open(os.path.join(BIN, "calls")) as f:
        return sum(line.startswith(prefix) for line in f)


args = sys.argv[1:]
call = " ".join(args[:4])
with open(os.path.join(BIN, "calls"), "a") as f:
    f.write(call + "\n")
fails, _, n = os.environ.get("FAILS", "").rpartition(" ")
if fails and call.startswith(fails) and nth(fails) == int(n):
    sys.exit(1)
if args[:2] == ["pr", "checks"]:
    os.remove(RUNNING)
elif args[:2] == ["pr", "ready"]:
    if "--undo" in args:
        os.remove(READY)
    else:
        open(READY, "w").close()
elif args[:2] == ["pr", "create"]:
    if not git("rev-list", "refs/heads/main..refs/heads/w"):
        sys.exit("pull request create failed: No commits between main and w")
    os.remove(NONE)
    if "--draft" not in args:
        open(READY, "w").close()
    with open(os.path.join(BIN, "body"), "w") as f:
        f.write(args[args.index("--body") + 1])
    print("https://github.com/o/r/pull/5")
elif args[:2] == ["pr", "list"]:
    print(json.dumps(pr_list(os.environ.get("HEADLESS") == str(nth("pr list")))))
elif args[:2] == ["pr", "view"]:
    body = os.path.join(BIN, "body")
    if os.path.exists(body):
        with open(body) as f:
            sys.stdout.write(f.read())
elif args[:2] == ["pr", "edit"]:
    body = args[args.index("--body") + 1]
    with open(os.path.join(BIN, "body"), "w") as f:
        f.write(body)
    edit = {"at": git("rev-parse", "refs/heads/w"), "body": body}
    with open(os.path.join(BIN, "edits"), "a") as f:
        f.write(json.dumps(edit) + "\n")
elif args[:2] == ["api", "graphql"]:
    print(json.dumps(graphql(next(a[6:] for a in args if a.startswith("query=")))))
