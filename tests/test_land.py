"""Tests for landing and cleanup commands."""

import json
import os
import subprocess
import time
import unittest

from tests.fixture import PullRequestCase, SandboxCase, check_run, review


class Close(PullRequestCase):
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

    def test_close_only_accepts_open_pull_requests_targeting_main(self):
        self.prs(check_run("test"))
        path = os.path.join(self.dir, "bin", "prs")
        with open(path) as f:
            prs = json.load(f)
        prs[0]["baseRefName"] = "other"
        with open(path, "w") as f:
            json.dump(prs, f)
        self.assertEqual(self.wl("close", "--apply"), (1, ["w has no open pull request"]))
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)
        listed = [c for c in self.calls() if c.startswith("pr list") and "--base main" in c]
        self.assertTrue(listed, self.calls())

    def test_close_refuses_when_local_main_has_unpushed_commits(self):
        self.prs(check_run("test"))
        old_origin_main = self.git("rev-parse", "origin/main")
        self.git("switch", "-q", "main")
        self.commit("m", "m\n", "Local main")
        self.git("switch", "-q", "w")
        for args in ((), ("--apply",), ("--no-merge",), ("--no-merge", "--apply")):
            with self.subTest(args):
                self.assertEqual(
                    self.wl("close", *args),
                    (1, ["main has local commits, switch to main to resolve"]),
                )
                self.assertEqual(self.git("rev-parse", "origin/main"), old_origin_main)
                self.assertEqual(self.git("branch", "--show-current"), "w")

    def test_close_lands_once_local_main_commits_are_moved_as_skill_says(self):
        self.prs(check_run("test"))
        self.git("switch", "-q", "main")
        local = self.commit("m", "m\n", "Local main")
        self.git("switch", "-q", "w")
        self.assertEqual(self.wl("close", "--apply")[0], 1)
        self.git("branch", "-q", "m", "main")
        self.git("branch", "-q", "-f", "main", "origin/main")
        self.assertEqual(
            self.wl("close", "--apply"), (0, ["w fast-forwarded", "r#94 closed", "w closed"])
        )
        self.assertEqual(self.git("rev-parse", "main"), self.tip)
        self.assertEqual(self.git("rev-parse", "m"), local)

    def test_landed_close_closes_pr_and_issues_before_a_blocked_switch_to_main(self):
        self.prs(check_run("test"))
        self.git("push", "-q", "origin", "w:main")
        other = self.other("main")
        with open(os.path.join(other, "extra"), "w") as f:
            f.write("from main\n")
        self.git("add", "extra", cwd=other)
        self.git("commit", "-q", "-m", "Add extra", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        with open(os.path.join(self.repo, "extra"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(
            self.wl("close"),
            (1, ["warning: dirty checkout!", "#5 closed", "r#94 closed", "main blocked"]),
        )
        self.assertIn("extra", self.stderr)
        self.assertEqual(self.git("branch", "--show-current"), "w")
        with open(os.path.join(self.repo, "extra")) as f:
            self.assertEqual(f.read(), "untracked\n")

    def test_landed_close_refuses_when_local_main_has_unpushed_commits(self):
        self.prs(check_run("test"))
        self.git("push", "-q", "origin", "w:main")
        self.git("switch", "-q", "main")
        self.commit("m", "m\n", "Local main")
        self.git("switch", "-q", "w")
        self.assertEqual(
            self.wl("close"), (1, ["main has local commits, switch to main to resolve"])
        )
        self.assertFalse([c for c in self.calls() if c.endswith(("close", "completed"))])
        self.assertEqual(self.git("branch", "--show-current"), "w")

    def test_close_refuses_a_checkout_with_uncommitted_changes(self):
        self.prs(check_run("test"))
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("edit\n")
        self.assertEqual(self.wl("close", "--apply"), (1, ["dirty"]))
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_close_refuses_an_unborn_branch_whose_origin_has_commits(self):
        self.git("switch", "-q", "--orphan", "unb")
        self.git("push", "-q", "origin", f"{self.tip}:refs/heads/unb")
        self.assertEqual(
            self.wl("close", "--no-gh", "--apply"), (1, ["unb differs from origin/unb"])
        )
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_close_asks_gh_only_for_pull_requests_on_main(self):
        self.prs(check_run("test"))
        with open(os.path.join(self.dir, "bin", "merged"), "w") as f:
            json.dump([{"headRefOid": self.tip, "baseRefName": "other"}], f)
        with open(os.path.join(self.dir, "bin", "gh"), "w") as f:
            f.write(
                '#!/bin/sh\nd=$(dirname "$0")\n'
                'case " $* " in *" merged "*) f=merged ;; *) f=prs ;; esac\n'
                "while [ $# -gt 0 ]; do case $1 in --base) b=$2 ;; esac; shift; done\n"
                'exec jq --arg b "$b" "map(select((.baseRefName // \\$b) == \\$b))" "$d/$f"\n'
            )
        self.assertEqual(
            self.wl("close")[1],
            ["w fast-forwarded (dry-run)", "r#94 closed (dry-run)", "w closed (dry-run)"],
        )

    def test_close_says_when_git_does_not_delete_the_branch(self):
        self.git("push", "-q", "origin", "w:main")
        self.git("switch", "-q", "-c", "v", "origin/main")
        self.commit("v", "v\n", "Add v [v]")
        self.git("push", "-q", "-u", "origin", "v", "v:main")
        self.git("worktree", "add", "-q", "--force", os.path.join(self.dir, "wt-v"), "v")
        self.assertEqual(self.wl("close", "--no-gh"), (1, ["v not deleted"]))
        self.assertIn("used by worktree", self.stderr)

    def test_close_says_which_issue_gh_does_not_close(self):
        self.prs(check_run("test"))
        self.assertEqual(
            self.wl("close", "--apply", env={"FAIL_GH": "issue close"}),
            (1, ["w fast-forwarded", "r#94 not closed", "w closed"]),
        )

    def test_discarding_close_says_when_gh_does_not_close_the_pull_request(self):
        self.prs()
        self.assertEqual(
            self.wl("close", "--no-merge", "--apply", env={"FAIL_GH": "pr close"}),
            (1, ["#5 not closed", "w discarded"]),
        )

    def test_a_comment_after_requested_changes_does_not_hide_them(self):
        self.prs(
            check_run("test"),
            reviews=[
                review("r", "CHANGES_REQUESTED", self.tip),
                review("r", "COMMENTED", self.tip, at="2026-01-02T00:00:00Z"),
            ],
        )
        self.assertEqual(self.wl("close", "--apply"), (1, ["#5 has changes requested"]))

    def test_review_lands_only_what_a_maintainer_approved_as_it_was(self):
        self.prs(
            check_run("test"),
            reviews=[
                review("w", "APPROVED", self.tip),
                review("bot", "APPROVED", self.tip),
                review("m", "COMMENTED", self.tip),
                review("", "APPROVED", self.tip),
            ],
        )
        self.assertEqual(
            self.wl("close", "--review"), (1, ["#5 not approved by a maintainer, review it"])
        )
        self.assertFalse([c for c in self.calls() if "/collaborators//" in c])
        self.prs(
            check_run("test"),
            reviews=[
                review("bot", "APPROVED", self.tip),
                review("a", "APPROVED", "0" * 40),
                review("m", "APPROVED", self.tip),
            ],
        )
        self.assertEqual(self.wl("close", "--review")[0], 0)
        role = f"api repos/{os.path.basename(self.dir)}/origin/collaborators/m/permission"
        self.assertEqual(
            self.wl("close", "--review", env={"FAIL_GH": role}), (1, ["gh failed"])
        )
        stale = self.tip
        self.tip = self.commit("g", "    g\n", "Add g [w]")
        self.git("push", "-q", "origin", "w")
        self.prs(check_run("test"), reviews=[review("m", "APPROVED", stale)])
        self.assertEqual(
            self.wl("close", "--apply", env={"REVIEW": "1"}), (1, ["#5 changed since review"])
        )
        indented = self.tip
        self.tip = self.commit("g", "  g\n", "Reindent g [w]", "--amend")
        self.git("push", "-q", "-f", "origin", "w")
        self.prs(check_run("test"), reviews=[review("m", "APPROVED", indented)])
        self.assertEqual(self.wl("close", "--review"), (1, ["#5 changed since review"]))
        self.prs(check_run("test"), reviews=[review("m", "APPROVED", "0" * 40)])
        self.assertEqual(self.wl("close", "--review"), (1, ["fetch failed"]))
        self.assertEqual(
            self.wl("close", "--review", "--no-gh"),
            (1, ["close --review needs gh, drop GH=0"]),
        )
        self.assertEqual(
            self.wl("close", "--no-merge", "--no-gh", env={"REVIEW": "1"})[1][-1],
            "w discarded (dry-run)",
        )
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("close", "--no-gh", env={"REVIEW": "1"}), (0, ["-"]))
        self.git("switch", "-q", "w")

        approved = self.tip
        other = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Main m", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        self.git("fetch", "-q", "origin")
        self.git("rebase", "-q", "origin/main")
        self.git("push", "-q", "-f", "origin", "w")
        self.tip = self.git("rev-parse", "HEAD")
        self.prs(
            check_run("test"),
            reviews=[
                review("a", "APPROVED", "0" * 40),
                review("m", "APPROVED", approved),
            ],
        )
        self.assertEqual(self.wl("close", "--review", "--apply")[1][0], "w fast-forwarded")
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_review_still_closes_an_already_landed_workline_with_no_gh(self):
        self.git("push", "-q", "origin", "w:main")
        self.assertEqual(self.wl("close", "--no-gh", env={"REVIEW": "1"}), (0, ["w closed"]))


class PrePush(PullRequestCase):
    """hooks/pre-push refuses a push to main but wl close's, which WL_COMMAND names."""

    def setUp(self):
        super().setUp()
        self.wl_hooks()
        self.prs(check_run("test"))

    def test_close_with_apply_lands(self):
        self.assertEqual(self.wl("close", "--apply")[1][0], "w fast-forwarded")
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_a_direct_push_to_main_is_refused_unless_unverified(self):
        with self.assertRaises(subprocess.CalledProcessError) as refused:
            self.git("push", "-q", "origin", "w:main")
        self.assertIn("pre-push: pushes to main are blocked", refused.exception.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.git("push", "-q", "--no-verify", "origin", "w:main")
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_a_command_overwrites_an_inherited_wl_command(self):
        hooks = os.path.join(self.dir, "hooks")
        os.makedirs(hooks)
        with open(os.path.join(hooks, "pre-push"), "w") as f:
            f.write(f'#!/bin/sh\necho "$WL_COMMAND" >"{self.dir}/command"\n')
        os.chmod(os.path.join(hooks, "pre-push"), 0o755)
        self.commit("f", "c\n", "Say c [w]")
        self.assertEqual(
            self.wl("push", env={**self.hooks_path(hooks), "WL_COMMAND": "close"})[0], 0
        )
        with open(os.path.join(self.dir, "command")) as f:
            self.assertEqual(f.read(), "push\n")


class Refusals(PullRequestCase):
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
        pr["isDraft"] = True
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
            (
                1,
                [
                    "origin/w not deleted: ! [remote rejected] w (pre-receive hook declined)",
                    "w not deleted",
                ],
            ),
        )
        self.assertEqual(
            self.wl("prune", "--apply", env={**env, "SAYS": "GH013: rules"}),
            (1, ["kept origin/w (protected)", "w not deleted"]),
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
            check=False,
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


class Prune(SandboxCase):
    """prune lists every branch that --apply deletes, and keeps what has not landed."""

    # gh pr list: the stub's pull requests on its --base.
    gh = """#!/bin/sh
while [ $# -gt 0 ]; do case $1 in --base) b=$2 ;; esac; shift; done
exec jq --arg b "$b" 'map(select((.baseRefName // $b) == $b))' "$(dirname "$0")/prs"
"""

    def test_prune_removes_stale_remote_ref_when_deleted_elsewhere(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main")
        self.git("switch", "-q", "main")
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write(
                "#!/bin/sh\nwhile read old new ref; do\n"
                '  [ "$ref" != refs/heads/w ] || { git update-ref -d "$ref"; exit 1; }\ndone\n'
            )
        os.chmod(hook, 0o755)
        code, out = self.wl("prune", "--no-gh", "--apply")
        self.assertEqual(code, 0, out)
        self.assertEqual(
            subprocess.run(
                ["git", "rev-parse", "--verify", "--quiet", "refs/remotes/origin/w"],
                check=False,
                cwd=self.repo,
                env=self.env,
            ).returncode,
            1,
        )

    def test_prune_ignores_non_main_merged_pr_and_colliding_local_tag(self):
        tip = self.commit("f", "b\n", "Unmerged [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("tag", "w", "origin/main")
        self.git("switch", "-q", "main")
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump(
                [
                    {
                        "headRefName": "w",
                        "headRefOid": tip,
                        "baseRefName": "release",
                        "isCrossRepository": False,
                    }
                ],
                f,
            )
        self.assertEqual(self.wl("prune", "--apply"), (0, ["-"]))
        self.assertEqual(self.git("rev-parse", "refs/heads/w"), tip)
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), tip)
        self.git("push", "-q", "origin", ":refs/heads/w")
        self.assertEqual(self.wl("prune", "--no-gh"), (0, ["kept w (unmerged)"]))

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

    def test_prune_deletes_a_rewritten_landed_branch_after_main_edits_the_same_lines(self):
        self.commit("f", "b\n", "Say b [w]")
        tip = self.commit("g", "g\n", "Add g [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("switch", "-q", "-c", "partial", "--track", "origin/w")
        self.commit("h", "h\n", "Extra [partial]")
        self.git("switch", "-q", "-c", "spaced", "--track", "origin/w")
        self.commit("g", "  g\n", "Add g [w]", "--amend")
        self.git("switch", "-q", "-c", "merged", "main")
        self.git("branch", "-q", "-u", "origin/w")
        self.git("merge", "-q", "--no-ff", "w", "-m", "Merge w")
        # Land the same patches rewritten under another branch name, then edit f again on main.
        self.git("switch", "-q", "-c", "b", "main")
        self.commit("f", "b\n", "Say b [b]")
        self.commit("g", "g\n", "Add g [b]")
        self.git("push", "-q", "origin", "b:main", ":refs/heads/w")
        self.commit("f", "c\n", "Say c [c]")
        self.git("push", "-q", "origin", "HEAD:main")
        self.git("switch", "-q", "main")
        self.git("branch", "-q", "-D", "b")
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([], f)
        kept = [
            "kept merged (unmerged)",
            "kept partial (unmerged)",
            "kept spaced (unmerged)",
        ]
        self.assertEqual(
            self.wl("prune"),
            (0, [f"deleted w at {tip[:7]} (dry-run)", *kept]),
        )
        self.assertEqual(self.wl("prune", "--apply"), (0, [f"deleted w at {tip[:7]}", *kept]))
        self.assertEqual(self.wl("prune"), (0, kept))


class Branches(SandboxCase):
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
