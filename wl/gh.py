"""GitHub CLI (gh) wrappers and pull-request state logic for wl."""

import datetime
import functools
import json
import os
import re
import subprocess
import sys
import time

from . import git

# origin as a fork, as fork_of gives it, once --upstream has wl work on its parent.
FORK = None


def run(*args, env=None):
    """Run gh, in env or wl's, on origin or under --upstream its parent, whatever gh's default
    repository: in a clone made with gh repo fork, that is the parent."""
    return subprocess.run(
        ["gh", *args],
        env={**(os.environ if env is None else env), "GH_REPO": repository()},
        check=False,
        capture_output=True,
        text=True,
    )


def parse_json(text, kind):
    """Parse JSON text expecting an instance of kind, else None."""
    try:
        found = json.loads(text)
    except ValueError:
        return None
    return found if isinstance(found, kind) else None


def repository():
    """The owner/name wl works on: origin, or under --upstream its parent."""
    return FORK["parent"] if FORK else origin()


@functools.cache
def origin():
    """The owner/name of origin, as its URL names it."""
    url = git.stdout("remote", "get-url", "origin")
    owner, name = re.split(r"[:/]", url.rstrip("/").removesuffix(".git"))[-2:]
    return f"{owner}/{name}"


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
    """List the workline's pull requests targeting main in state: those not from a fork, or
    under --upstream those from origin. Returns None when gh failed."""
    fields += ",headRepositoryOwner" if FORK else ",isCrossRepository"
    p = hushed(
        "pr", "list", "--state", state, "--base", "main", *args, "--json", fields, "-q", "."
    )
    if p.returncode != 0:
        return None
    found = parse_json(p.stdout.strip() or "[]", list)
    if found is None:
        return None
    return [pr for pr in found if _ours(pr)]


def _ours(pr):
    if FORK:
        return (pr.get("headRepositoryOwner") or {}).get("login") == FORK["owner"]
    return not pr.get("isCrossRepository")


FORK_QUERY = """
query($owner: String!, $repo: String!) {
  repository(owner: $owner, name: $repo) {
    nameWithOwner
    owner { login }
    parent { nameWithOwner ref(qualifiedName: "refs/heads/main") { target { oid } } }
  }
}"""


def fork_of():
    """origin as a fork: {repo, owner, parent, main}, its owner/name, its owner's login, its
    parent's owner/name and the commit of the parent's main. {} when it is not a fork, None
    when gh failed."""
    owner, name = origin().split("/")
    fields = ("-f", f"owner={owner}", "-f", f"repo={name}", "-f", f"query={FORK_QUERY}")
    p = hushed("api", "graphql", *fields, "--jq", ".data.repository")
    repo = parse_json(p.stdout, dict) if p.returncode == 0 else None
    if repo is None:
        return None
    parent = repo["parent"]
    if not parent:
        return {}
    return {
        "repo": repo["nameWithOwner"],
        "owner": repo["owner"]["login"],
        "parent": parent["nameWithOwner"],
        "main": parent["ref"]["target"]["oid"] if parent["ref"] else "",
    }


def pr_body(number):
    """The body of a pull request, or None when gh failed."""
    p = hushed("pr", "view", number, "--json", "body", "-q", ".body")
    return p.stdout if p.returncode == 0 else None


def _parse_iso(ts):
    return datetime.datetime.fromisoformat(ts).timestamp()


def check_state(pr):
    """State of a pull request's checks from the latest run of each:
    {state, names} for failed/running/passed/waiting, with the counts passed and skipped when
    passed, or None for no checks."""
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
    skipped = 0
    for key in sorted(runs):
        latest = max(runs[key], key=_recency)
        names[_outcome(latest)].append(latest.get("name") or latest.get("context"))
        skipped += latest.get("conclusion") == "SKIPPED"
    for state in ("failed", "running"):
        if names[state]:
            return {"state": state, "names": names[state]}
    passed = len(names["passed"]) - skipped
    return {"state": "passed", "names": [], "passed": passed, "skipped": skipped}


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


def tally(state):
    """How many checks of a passed check_state passed and were skipped, or no checks for None."""
    if state is None:
        return "no checks"
    passed = f"{state['passed']} passed"
    return f"{passed}, {state['skipped']} skipped" if state["skipped"] else passed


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


def approvals(pr):
    """(login, commit OID) of each reviewer whose latest opinion approves."""
    return [
        (r["author"]["login"], (r.get("commit") or {}).get("oid"))
        for r in opinions(pr)
        if r.get("state") == "APPROVED" and (r.get("author") or {}).get("login")
    ]


def maintains(login):
    """True when login has Maintain or Admin on the repository, None when gh failed."""
    # gh pr list --json reviews selects author{login} without __typename: a GitHub App bot
    # comes back as its bare slug (no [bot]), which 404s here ("is not a user") unless an
    # unrelated user shares that login (e.g. claude[bot] vs user claude).
    p = run(
        "api", f"repos/{repository()}/collaborators/{login}/permission", "--jq", ".role_name"
    )
    if p.returncode:
        if "is not a user" in p.stderr and "HTTP 404" in p.stderr:
            return False
        sys.stderr.write(p.stderr)
        return None
    return p.stdout.strip() in ("maintain", "admin")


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
            "approvals": approvals(pr),
            "closes": closes_list(pr),
        }
        for pr in found
    ]


PENDING = ("waiting", "running")
HEAD_WAIT = 30
# Seconds between two looks at a pull request; tests/traced-wl shortens them.
HEAD_POLL = 2
WATCH_PAUSE = 5


def settle(branch, pr):
    """Wait for pr, of pr_states, to have origin/<branch> as its head, for a while, then for its
    checks to finish. Returns pr then, or None when gh failed."""
    pr = _wait_head(branch, pr)
    while pr is not None and checks(pr) in PENDING:
        if checks(pr) == "running":
            run("pr", "checks", str(pr["number"]), "--watch")
        found = pr_states(branch)
        pr = found[0] if found else None
        if pr is not None and checks(pr) in PENDING:  # gh may see them done when wl does not
            time.sleep(WATCH_PAUSE)
    return pr


def checks(pr):
    """The state of the checks of pr, of pr_states, or None for none."""
    return (pr["checks"] or {}).get("state")


def _wait_head(branch, pr):
    """Wait briefly for the PR head to catch up to origin/<branch> after a push, or None on gh
    error."""
    remote = git.rev_parse(git.remote_ref(branch))
    if not remote or not pr["head"] or pr["head"] == remote:
        return pr
    if git.fetch("origin"):
        remote = git.rev_parse(git.remote_ref(branch))
    deadline = time.monotonic() + HEAD_WAIT
    while remote and pr["head"] and pr["head"] != remote and time.monotonic() < deadline:
        time.sleep(HEAD_POLL)
        found = pr_states(branch)
        if not found:
            return None
        pr = found[0]
    return pr


ROLLUP = """
fragment rollup on Commit {
  statusCheckRollup {
    contexts(first: 100) {
      nodes {
        __typename
        ... on CheckRun {
          name status conclusion startedAt
          checkSuite { workflowRun { workflow { name } } }
        }
        ... on StatusContext { context state }
      }
    }
  }
}"""


TEST = "Test"  # the required check, by enterprise-R's convention


def passed(shas):
    """The commits of shas whose checks passed with a run of Test that succeeded, not only
    skipped as on a draft, in one gh call, or None when gh failed."""
    if not shas:  # pragma: no cover
        return set()
    commits = " ".join(
        f'c{i}: object(oid: "{sha}") {{ ...rollup }}' for i, sha in enumerate(shas)
    )
    query = (
        "query($owner: String!, $repo: String!) "
        f"{{ repository(owner: $owner, name: $repo) {{ {commits} }} }}{ROLLUP}"
    )
    fields = ("-F", "owner={owner}", "-F", "repo={repo}", "-f", f"query={query}")
    p = hushed("api", "graphql", *fields, "--jq", ".data.repository")
    repo = parse_json(p.stdout, dict) if p.returncode == 0 else None
    if repo is None:
        return None
    out = set()
    for i, sha in enumerate(shas):
        rollup = (repo.get(f"c{i}") or {}).get("statusCheckRollup") or {}
        nodes = [_flat(node) for node in (rollup.get("contexts") or {}).get("nodes") or []]
        state = (check_state({"statusCheckRollup": nodes}) or {}).get("state")
        tested = any(n.get("name") == TEST and n.get("conclusion") == "SUCCESS" for n in nodes)
        if state == "passed" and tested:
            out.add(sha)
    return out


def _flat(node):
    """A check run of the commit query as statusCheckRollup gives it on a pull request."""
    workflow_run = (node.get("checkSuite") or {}).get("workflowRun") or {}
    return {**node, "workflowName": (workflow_run.get("workflow") or {}).get("name") or ""}


def open_pr(branch, fields):
    """The fields of the open pull request of branch, {} when there is none, or None when gh
    failed."""
    found = prs("open", fields, "--head", branch)
    return None if found is None else next(iter(found), {})


def user_env(user):
    """wl's environment, with gh acting as user when set. None once said user is not logged
    in."""
    env = dict(os.environ)
    if user:
        token = run("auth", "token", "--user", user)
        if token.returncode != 0:
            print(f"{user} not logged in, gh auth login")
            return None
        env["GH_TOKEN"] = token.stdout.strip()
    return env


def said_failed(p):
    """Print the first line of what gh said on failing. Returns whether p failed."""
    if p.returncode != 0:
        print(p.stderr.strip().partition("\n")[0] or "gh failed")
    return p.returncode != 0


def create_pr(branch, body, draft, user):
    """Open the pull request of branch onto main, titled branch, a draft when draft, as user
    when set, and print its URL. Returns the URL, or None once said why gh could not."""
    env = user_env(user)
    if env is None:
        return None
    head = f"{FORK['owner']}:{branch}" if FORK else branch
    as_draft = ("--draft",) if draft else ()
    how = (*as_draft, "--base", "main", "--head", head, "--title", branch, "--body", body)
    p = run("pr", "create", *how, env=env)
    if said_failed(p):
        return None
    url = p.stdout.strip()
    print(url)
    return url


def new_body(existing, issues, tip, pending=None):
    """Build a pull request body: the commit subjects over origin/main up to tip, then a Closes
    line for each issue, those of the existing body first. pending, the shas whose checks have
    not passed, lists each subject as a task, checked where its checks passed. With none, each
    subject keeps its dash."""
    if pending is None:
        commits = git.stdout("log", "--reverse", "--format=- %s", f"{git.ORIGIN_MAIN}..{tip}")
    else:
        log = (
            git.stdout("log", "--reverse", "--format=%H %s", f"{git.ORIGIN_MAIN}..{tip}") or ""
        )
        lines = []
        for line in log.splitlines():
            sha, subject = line.partition(" ")[::2]
            lines.append(f"- [{' ' if sha in pending else 'x'}] {subject}")
        commits = "\n".join(lines)
    kept = [
        line for line in existing.splitlines() if re.match(r"closes[: ]", line, re.IGNORECASE)
    ]
    added = [f"Closes {issue if '#' in issue else f'#{issue}'}" for issue in issues]
    closes = {}
    for line in kept + added:
        issue = line.partition(" ")[2].lstrip(":").lstrip(" ")
        closes.setdefault(issue, line)
    return "\n".join(filter(None, [commits, *closes.values()]))
