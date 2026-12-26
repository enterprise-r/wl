"""up: fetch and fast-forward; return to main once landed."""

from dataclasses import dataclass, field

from ... import gh, git, workline
from ...output import emit, log_commits, log_lines

OPTS = {"--apply", "--json", "--upstream"}
WORKLINE = "[<w>]"
ANY_BRANCH = True  # it moves to <w>


@dataclass
class Report:
    """What up did, printed at its end."""

    as_json: bool
    notes: list = field(default_factory=list)
    came: str = ""  # range of the commits that came in
    local: str = ""  # range of the local commits origin does not have, on a diverged branch

    def end(self, code, outcome, *notes):
        """Print the report, with these last notes. Returns the exit code."""
        note = "\n".join([*self.notes, *notes])
        if not self.as_json:
            if self.local:
                log_lines("--format=local %h %s", self.local)
            if self.came:
                log_lines("--reverse", "--format=%h %s", self.came)
            print(note or "-")
            return code

        commits = [] if not self.came else log_commits(self.came)
        if commits is None:  # pragma: no cover
            return 1
        data = {
            "branch": git.head_branch(),
            "outcome": outcome,
            "note": note or None,
            "commits": commits,
        }
        if outcome == "reset":
            dropped = log_commits(self.local)
            if dropped is None:  # pragma: no cover
                return 1
            data["dropped"] = dropped
        emit(data)
        return code


def run(opts):
    synced = False
    if opts.upstream:
        if not opts.gh:
            print("up needs gh to sync the fork, drop GH=0")
            return 1
        synced = _sync()
        if synced is None:
            return 1
    if not workline.fetch():
        return 1
    report = Report(opts.json)
    b = git.head_branch()
    joins = bool(opts.branch) and b != opts.branch
    if joins:
        if not git.has_ref(f"refs/remotes/origin/{opts.branch}"):
            return 0
        if b != "main":
            note = f"{b or 'HEAD'} checked out, switch to main to join {opts.branch}"
            return report.end(1, "blocked", note)
        b = opts.branch
        rc = _join(b, opts, report)
        if rc is not None:
            return rc
    if not b:
        print("detached")
        return 1
    if not git.has_branch(b):
        return report.end(0, "none")
    if synced and b != "main":
        report.notes.append("origin/main synced")

    target = git.stdout("rev-parse", "--abbrev-ref", "--symbolic-full-name", f"{b}@{{u}}")
    if not target or not git.has_ref(target):
        target = f"origin/{b}"
    if not git.has_ref(target):
        return _leave(b, target, opts, report)

    if git.rev_parse(b) == git.rev_parse(target):
        outcome = "joined" if joins else "none"
    else:
        outcome = _follow(b, target, opts, report)
        if not outcome:  # pragma: no cover
            return 1
    if b != "main":
        git.save_lease(b)
    # Diverged without --apply: nothing synced.
    return report.end(1 if outcome in ("blocked", "diverged") else 0, outcome)


def _sync():
    """Sync origin's main on GitHub from its parent. Returns whether it synced, or None once
    said why it could not."""
    if git.rev_parse("origin/main") == gh.FORK["main"]:
        return False
    p = gh.run("repo", "sync", gh.FORK["repo"], "--branch", "main")
    if p.returncode != 0:
        print(p.stderr.strip().partition("\n")[0] or "gh failed")
        return None
    return True


def _join(b, opts, report):
    """Switch from main to b, which origin has. Returns an exit code when it stops there."""
    exists = git.has_branch(b)
    if exists and not git.is_ancestor(b, f"origin/{b}"):
        return report.end(1, "blocked", f"{b} has local commits, branch switches to it")
    git.wipe(opts.bin)
    if not git.tracked_clean():
        return report.end(1, "blocked", f"main dirty, commit or reset to join {b}")
    how = [b] if exists else ["-c", b, "--track", f"origin/{b}"]
    if not git.do("switch", "--quiet", *how):
        return report.end(1, "blocked", f"{b} blocked")
    report.notes.append(f"{b} joined")
    return None


def _leave(b, target, opts, report):
    """Return to main from b, whose upstream is gone, once landed. Returns the exit code."""
    if b == "main" or not git.upstream_gone(b):
        return report.end(0, "none", f"no {target}")
    if not git.has_ref("origin/main"):
        print("no origin/main")
        return 1
    if not git.landed(b):
        if not opts.json:
            _print_unmerged(b)
        return report.end(1, "unmerged", f"{b} unmerged")
    git.wipe(opts.bin)
    was = git.rev_parse("refs/heads/main")
    main = git.rev_parse("origin/main")
    ff = (
        bool(was)
        and git.is_ancestor(was, main)
        and git.do("update-ref", "refs/heads/main", main, was)
    )
    if not git.do("switch", "--quiet", "main"):
        if ff:
            git.do("update-ref", "refs/heads/main", was, main)
        return report.end(1, "blocked", f"{b} blocked")
    if not ff and not git.fast_forward("origin/main"):
        return report.end(1, "blocked", "main blocked")
    report.came = f"{was or git.rev_parse('HEAD')}..origin/main"
    return report.end(0, "on-main", f"{b} on main")


def _print_unmerged(b):
    """Print the diff stat of what merging b into origin/main would change."""
    # Exits 1 on conflicts, the merged tree still its first line.
    merge = git.run("merge-tree", "--write-tree", "origin/main", b)
    if merge.returncode in (0, 1):
        merged = merge.stdout.splitlines()[0]
        stat = git.stdout("diff", "--stat", "origin/main^{tree}", merged)
        if stat:
            print(stat)


def _follow(b, target, opts, report):
    """Move b, the current branch, to target where it can. Returns the outcome, or None when
    git refused to reset."""
    was = git.rev_parse(b)
    if git.is_ancestor(b, target):
        if not git.fast_forward(target):
            report.notes.append(f"{b} blocked")
            return "blocked"
        report.came = f"{was}..{target}"
        report.notes.append(f"{b} up")
        return "up"
    if git.is_ancestor(target, b):
        report.notes.append(f"{b} ahead of origin/{b}, push it")
        return "ahead"

    if not opts.apply:
        report.local = f"{target}..{was}"
        keep = f", rebase onto {target} keeps both" if b != "main" else ""
        report.notes += [f"{b} diverged{keep}", f"{b} reset (dry-run)"]
        return "diverged"
    git.wipe(opts.bin)
    if not git.tracked_clean():
        report.notes.append("dirty")
        return "blocked"
    if not git.do("reset", "--quiet", "--hard", target):  # pragma: no cover
        return None
    report.local = f"{target}..{was}"
    report.came = f"{was}..{target}"
    report.notes.append(f"{b} reset")
    return "reset"
