"""Tests for landing and cleanup commands."""

import json
import os
import subprocess
import time
import unittest

from tests.fixture import PullRequestFixture, Workline, check_run, review


class Close(PullRequestFixture):
    """close lands a pull request at the tip that review and checks let through, closes its
    issues, and leaves the pull request for GitHub to close."""

    def test_failed_or_running_checks_are_refused(self):
        self.prs(
            check_run("lint"),
            check_run("test", "FAILURE"),
            check_run("build", None, "IN_PROGRESS"),
        )
        for args in ((), ("--apply",)):
            self.assertEqual(self.wl("close", *args), (1, ["#5 checks failed: test"]))
        self.prs(check_run("test"), check_run("build", None, "QUEUED"))
        self.assertEqual(self.wl("close", "--apply"), (1, ["#5 checks running: build"]))
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_no_checks_are_refused_while_due_or_where_workflows_run_until_settled(self):
        self.prs(updated=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        self.assertEqual(self.wl("close", "--apply"), (1, ["#5 no checks yet"]))
        os.makedirs(os.path.join(self.repo, ".github", "workflows"))
        self.tip = self.commit(".github/workflows/ci.yml", "on: pull_request\n", "Add CI [w]")
        self.git("push", "-q", "origin", "w")
        self.prs()
        self.assertEqual(
            self.wl("close", "--apply"), (1, ["#5 no checks, its workflows have not run"])
        )
        self.prs(check_run("test"))
        self.assertEqual(self.wl("close", "--apply")[1][0], "w fast-forwarded")

    def test_a_workline_squashed_onto_main_is_closed(self):
        self.prs()
        squash = self.git("commit-tree", "w^{tree}", "-p", "main", "-m", "Say b (#5)")
        self.git("push", "-q", "origin", f"{squash}:main")
        self.assertEqual(
            self.wl("close", "--apply"), (0, ["#5 closed", "r#94 closed", "w closed"])
        )
        self.assertEqual(self.git("rev-parse", "origin/main"), squash)

    def test_landing_closes_the_issues_and_leaves_the_pull_request(self):
        self.prs(
            check_run("test"),
            {"__typename": "StatusContext", "context": "ci", "state": "SUCCESS"},
        )
        closed = ["w fast-forwarded", "r#94 closed", "w closed"]
        self.assertEqual(self.wl("close"), (0, [f"{line} (dry-run)" for line in closed]))
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assertEqual(self.wl("close", "--apply"), (0, closed))
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assertIn("issue close 94 --repo o/r --reason completed", self.calls())
        self.assertFalse([c for c in self.calls() if c.startswith("pr close")])

    def test_a_landed_workline_closes_its_pull_request_and_issues(self):
        self.prs()
        self.git("push", "-q", "origin", "w:main")
        self.assertEqual(self.wl("close"), (0, ["#5 closed", "r#94 closed", "w closed"]))

    def test_a_discard_is_listed_as_its_run_prints_it(self):
        self.prs()
        code, out = self.wl("close", "--no-merge")
        self.assertEqual(
            (code, out[1:]), (0, ["#5 closed (dry-run)", "w discarded (dry-run)"])
        )
        self.assertRegex(out[0], r"^discarded [0-9a-f]+ Say b \[w\]$")
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.assertEqual(
            self.wl("close", "--no-merge", "--apply"), (0, ["#5 closed", "w discarded"])
        )

    def test_a_forks_pull_request_of_the_same_name_is_left(self):
        self.prs()
        path = os.path.join(self.dir, "bin", "prs")
        with open(path) as f:
            prs = json.load(f)
        prs[0]["isCrossRepository"] = True
        with open(path, "w") as f:
            json.dump(prs, f)
        self.git("push", "-q", "origin", "w:main")
        self.assertEqual(self.wl("close"), (0, ["w closed"]))

    def test_a_dirty_checkout_warns_on_dry_run_and_is_refused_before_landing(self):
        self.prs(check_run("test"))
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")
        code, out = self.wl("close")
        self.assertEqual(
            (code, out[0], out[-1]), (0, "warning: dirty checkout!", "w closed (dry-run)")
        )
        self.assertEqual(self.wl("close", "--apply"), (1, ["dirty"]))
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.assertEqual(
            self.wl("close", "--apply", env={"BIN": "1"}),
            (0, ["w fast-forwarded", "r#94 closed", "w closed"]),
        )
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)


class Refusals(PullRequestFixture):
    """close says why it does not land, and close and prune say what origin refused."""

    def setUp(self):
        super().setUp()
        self.refusing_origin()

    def test_close_says_why_it_does_not_land(self):
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("close"), (0, ["-"]))
        self.git("switch", "-q", "--orphan", "v")
        self.assertEqual(self.wl("close"), (0, ["-"]))
        self.git("switch", "-q", "w")
        self.prs(check_run("test"), head="0" * 40)
        self.assertEqual(self.wl("close"), (1, [f"#5 is at 0000000, not {self.tip[:7]}"]))
        self.prs(check_run("test"), reviews=[review("r", "CHANGES_REQUESTED", self.tip)])
        with open(os.path.join(self.dir, "bin", "prs")) as f:
            [pr] = json.load(f)
        pr["isDraft"], pr["latestReviews"] = True, pr["reviews"]
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([pr], f)
        self.assertEqual(
            self.wl("close"), (1, ["#5 is a draft, ready it", "#5 has changes requested"])
        )
        self.commit("g", "g\n", "Add g [w]")
        self.assertEqual(self.wl("close", "--no-gh"), (1, ["w differs from origin/w"]))
        self.git("push", "-q", "origin", "w")
        other = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Main m", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        self.assertEqual(self.wl("close", "--no-gh"), (1, ["w not on origin/main, rebase it"]))

    def test_close_says_what_origin_refused(self):
        env = {"GH": "0"}
        refused = {**env, "REFUSE": "main", "SAYS": "no"}
        self.assertEqual(self.wl("close", "--apply", env=refused), (1, ["push failed"]))
        self.assertIn("pre-receive hook declined", self.stderr)
        protected = {**env, "REFUSE": "w", "SAYS": "GH006: Protected branch update failed"}
        self.assertEqual(
            self.wl("close", "--apply", env=protected),
            (0, ["w fast-forwarded", "kept origin/w (protected)", "w closed"]),
        )

    def test_close_takes_origin_w_deleted_first_as_deleted(self):
        """GitHub deletes the head branch of a merged pull request, racing close's delete."""
        with open(os.path.join(self.origin, "hooks", "pre-receive"), "w") as f:
            f.write(
                "#!/bin/sh\nwhile read old new ref; do\n"
                '  [ "$ref" != refs/heads/w ] || { git update-ref -d "$ref"; exit 1; }\ndone\n'
            )
        self.assertEqual(
            self.wl("close", "--apply", env={"GH": "0"}), (0, ["w fast-forwarded", "w closed"])
        )

    def test_close_fails_when_cleanup_fails(self):
        self.assertEqual(
            self.wl("close", "--apply", env={"GH": "0", "REFUSE": "w", "SAYS": "no"}),
            (
                1,
                [
                    "w fast-forwarded",
                    "origin/w not deleted: ! [remote rejected] w (pre-receive hook declined)",
                    "w closed",
                ],
            ),
        )
        self.git("switch", "-q", "-c", "v", "origin/main")
        self.tip = self.commit("g", "g\n", "Add g [v]")
        self.git("push", "-q", "-u", "origin", "v")
        self.prs(check_run("test"))
        self.assertEqual(
            self.wl("close", "--apply", env={"FAIL_GH": "issue close"}),
            (1, ["v fast-forwarded", "r#94 not closed", "v closed"]),
        )
        self.git("switch", "-q", "-c", "u", "origin/main")
        self.tip = self.commit("h", "h\n", "Add h [u]")
        self.git("push", "-q", "-u", "origin", "u")
        self.prs()
        self.assertEqual(
            self.wl("close", "--no-merge", "--apply", env={"FAIL_GH": "pr close"}),
            (1, ["#5 not closed", "u discarded"]),
        )

    def test_prune_says_what_origin_refused(self):
        env = {"GH": "0", "REFUSE": "w"}
        self.git("push", "-q", "origin", "w:main")
        self.git("switch", "-q", "main")
        wt = os.path.join(self.dir, "wt")
        self.git("worktree", "add", "-q", wt, "w")
        self.assertEqual(
            self.wl("prune", "--apply", env={**env, "SAYS": "no"}),
            (1, ["origin/w not deleted: ! [remote rejected] w (pre-receive hook declined)"]),
        )
        self.assertEqual(
            self.wl("prune", "--apply", env={**env, "SAYS": "GH013: rules"}),
            (1, ["kept origin/w (protected)"]),
        )
        self.git("worktree", "remove", wt)
        self.assertEqual(
            self.wl("prune", "--apply", env={**env, "SAYS": "GH013: rules"}),
            (0, ["kept origin/w (protected)", f"deleted w at {self.tip[:7]}"]),
        )

    def test_prune_says_what_git_refused_in_english_under_any_locale(self):
        """German, unlike Italian, translates the fatal: that marks the reason."""
        self.git("push", "-q", "origin", "w:main")
        self.git("switch", "-q", "main")
        nowhere = os.path.join(self.dir, "nowhere")
        n = int(self.env["GIT_CONFIG_COUNT"])
        env = {
            "GH": "0",
            "LC_ALL": "en_US.UTF-8",
            "LANGUAGE": "de",
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "remote.origin.pushurl",
            f"GIT_CONFIG_VALUE_{n}": nowhere,
        }
        german = subprocess.run(
            ["git", "push", "origin", "--delete", "w"],
            cwd=self.repo,
            env={**self.env, **env},
            capture_output=True,
            text=True,
        )
        self.assertTrue(german.stderr.startswith("Schwerwiegend:"), german.stderr)
        refused = f"fatal: '{nowhere}' does not appear to be a git repository"
        self.assertEqual(
            self.wl("prune", "--apply", env=env),
            (1, [f"origin/w not deleted: {refused}", f"deleted w at {self.tip[:7]}"]),
        )


class Prune(Workline):
    """prune lists every branch that --apply deletes, and keeps what has not landed."""

    gh = """#!/bin/sh
cat "$(dirname "$0")/prs"
"""

    def test_a_landed_branch_level_with_its_upstream_is_listed_too(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main", "main:archive/old", "main:new")
        tip = self.git("rev-parse", "w")
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([{"headRefName": "w", "headRefOid": tip}], f)
        self.git("switch", "-q", "-c", "v", "--track", "origin/w")
        self.commit("g", "g\n", "Not pushed [v]")
        self.git("switch", "-q", "main")
        deleted = [f"deleted origin/w at {tip[:7]}", f"deleted w at {tip[:7]}"]
        listed = [f"{line} (dry-run)" for line in deleted]
        self.assertEqual(self.wl("prune"), (0, [*listed, "kept v (unmerged)"]))
        self.assertEqual(self.wl("prune", "--apply"), (0, [*deleted, "kept v (unmerged)"]))
        self.assertEqual(self.wl("prune"), (0, ["kept v (unmerged)"]))
        self.assertEqual(
            self.git("for-each-ref", "--format=%(refname:lstrip=2)", cwd=self.origin).split(),
            ["archive/old", "main", "new"],
        )


class Branches(Workline):
    """branches lists the live branches, local or on origin, with their latest pull request:
    not main, archive/ or what prune deletes."""

    gh = """#!/bin/sh
while [ $# -gt 0 ]; do case $1 in -q) q=$2 ;; esac; shift; done
echo '[
 {"headRefName": "open", "headRefOid": "0", "number": 12, "state": "OPEN", "isDraft": false,
  "isCrossRepository": false},
 {"headRefName": "v", "headRefOid": "0", "number": 7, "state": "OPEN", "isDraft": true,
  "isCrossRepository": false},
 {"headRefName": "v", "headRefOid": "0", "number": 3, "state": "CLOSED", "isDraft": false,
  "isCrossRepository": false},
 {"headRefName": "here", "headRefOid": "0", "number": 8, "state": "OPEN", "isDraft": false,
  "isCrossRepository": false},
 {"headRefName": "ink", "headRefOid": "0", "number": 4, "state": "OPEN", "isDraft": true,
  "isCrossRepository": false},
 {"headRefName": "w", "headRefOid": "0", "number": 9, "state": "OPEN", "isDraft": false,
  "isCrossRepository": true}]' | jq -r "$q"
"""  # gh pr list lists the newest first; w's is from a fork

    def test_each_live_branch_says_where_it_is_and_its_latest_pull_request(self):
        self.commit("f", "b\n", "Say b [w]")
        for ref in ("w:v", "w:open", "w:archive/v", "main:landed"):
            self.git("push", "-q", "origin", ref)
        self.git("branch", "here")
        self.git("branch", "ink")
        code, out = self.wl("branches", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(out), 1, out)
        self.assertEqual(
            json.loads(out[0])["branches"],
            [
                {
                    "name": "here",
                    "local": True,
                    "origin": False,
                    "pr": {"number": 8, "state": "OPEN", "draft": False},
                },
                {
                    "name": "ink",
                    "local": True,
                    "origin": False,
                    "pr": {"number": 4, "state": "OPEN", "draft": True},
                },
                {"name": "landed", "local": False, "origin": True, "pr": None},
                {
                    "name": "open",
                    "local": False,
                    "origin": True,
                    "pr": {"number": 12, "state": "OPEN", "draft": False},
                },
                {
                    "name": "v",
                    "local": False,
                    "origin": True,
                    "pr": {"number": 7, "state": "OPEN", "draft": True},
                },
                {"name": "w", "local": True, "origin": False, "pr": None},
            ],
        )
        self.assertEqual(
            self.wl("branches"),
            (
                0,
                [
                    "here local OPEN #8",
                    "ink local OPEN #4 draft",
                    "landed no PR",
                    "open OPEN #12",
                    "v OPEN #7 draft",
                    "w local no PR",
                ],
            ),
        )
        self.assertEqual(
            self.wl("branches", "--no-gh"),
            (0, ["here local", "ink local", "open", "v", "w local"]),
        )


if __name__ == "__main__":
    unittest.main()
