"""Tests for local branch, sync, and rewrite commands."""

import json
import os
import unittest

from tests.fixture import FORK_GH, SandboxCase


class Up(SandboxCase):
    """up fast-forwards, resets a diverged workline on --apply, joins one from main, and returns
    one that landed to main."""

    def test_the_commits_that_came_in_are_listed_and_saved_as_the_lease(self):
        self.git("push", "-q", "-u", "origin", "w")
        other = self.other()
        self.git(
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "Say c [w #5]",
            "-m",
            "Mechanical: format",
            cwd=other,
        )
        self.git("push", "-q", "origin", "w", cwd=other)
        sha = self.git("rev-parse", "--short", "HEAD", cwd=other)
        self.assertEqual(
            self.members("up"),
            {
                "branch": "w",
                "outcome": "up",
                "note": "w up",
                "commits": [
                    {
                        "sha": sha,
                        "subject": "Say c",
                        "fixup": None,
                        "tag": "w",
                        "issues": ["#5"],
                        "workline": "w",
                        "mechanical": True,
                    }
                ],
            },
        )
        self.assertEqual(
            self.git("rev-parse", "refs/wl/lease/w"), self.git("rev-parse", "HEAD", cwd=other)
        )
        self.assertEqual(self.members("up")["outcome"], "none")

    def test_a_reset_lists_the_commits_it_dropped(self):
        self.git("push", "-q", "-u", "origin", "w")
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Say c", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        self.commit("f", "b\n", "Say b")
        self.assertEqual(self.wl("up")[0], 1)
        code, out = self.wl("up", "--json")
        self.assertEqual(code, 1, out)
        diverged = json.loads(out[0])
        self.assertEqual((diverged["outcome"], diverged["commits"]), ("diverged", []))
        self.assertEqual(
            diverged["note"],
            "w diverged, rebase onto origin/w keeps both\nw reset (dry-run)",
        )
        reset = self.members("up", "--apply")
        self.assertEqual(reset["outcome"], "reset")
        self.assertEqual([c["subject"] for c in reset["commits"]], ["Say c"])
        self.assertEqual([c["subject"] for c in reset["dropped"]], ["Say b"])

    def test_diverged_reset_preserves_colliding_untracked_files_and_keeps_unrelated(self):
        self.git("push", "-q", "-u", "origin", "w")
        other = self.other()
        with open(os.path.join(other, "g"), "w") as f:
            f.write("from origin\n")
        self.git("add", "g", cwd=other)
        self.git("commit", "-q", "-m", "Add g", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        head = self.commit("f", "b\n", "Say b")
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("my untracked g\n")
        with open(os.path.join(self.repo, "keep"), "w") as f:
            f.write("unrelated\n")
        self.assertEqual(self.wl("up", "--apply"), (1, ["w blocked"]))
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        with open(os.path.join(self.repo, "g")) as f:
            self.assertEqual(f.read(), "my untracked g\n")
        code, out = self.wl("up", "--apply", "--json")
        self.assertEqual((code, json.loads(out[0])["outcome"]), (1, "blocked"))
        self.assertEqual(json.loads(out[0])["note"], "w blocked")
        os.remove(os.path.join(self.repo, "g"))
        self.assertEqual(self.wl("up", "--apply")[0], 0)
        with open(os.path.join(self.repo, "keep")) as f:
            self.assertEqual(f.read(), "unrelated\n")

    def test_joining_local_workline_behind_origin_updates_atomically_and_sets_tracking(self):
        self.git("push", "-q", "origin", "main:v")
        self.git("branch", "-q", "v", "main")  # local v behind origin/v, no upstream set
        other = self.other("v")
        with open(os.path.join(other, "g"), "w") as f:
            f.write("g\n")
        self.git("add", "g", cwd=other)
        self.git("commit", "-q", "-m", "Add g [v]", cwd=other)
        remote_tip = self.git("rev-parse", "HEAD", cwd=other)
        self.git("push", "-q", "origin", "v", cwd=other)
        self.git("switch", "-q", "main")
        old_v = self.git("rev-parse", "v")
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(self.wl("up", "v"), (1, ["v blocked"]))
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.git("rev-parse", "v"), old_v)
        os.remove(os.path.join(self.repo, "g"))
        code, out = self.wl("up", "v")
        self.assertEqual((code, out[-1]), (0, "v joined"))
        self.assertIn("Add g [v]", out[0])
        self.assertEqual(self.git("branch", "--show-current"), "v")
        self.assertEqual(self.git("rev-parse", "HEAD"), remote_tip)
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "v@{u}"), "origin/v")

    def test_leaving_works_without_local_main_and_ignores_colliding_branch_tag(self):
        self.commit("f", "b\n", "Unmerged [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("push", "-q", "origin", "--delete", "w")
        self.git("tag", "w", "origin/main")
        code, out = self.wl("up")
        self.assertEqual((code, out[-1]), (1, "w unmerged"))
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.git("push", "-q", "origin", "refs/heads/w:refs/heads/main")
        self.git("branch", "-q", "-D", "main")
        self.git("remote", "add", "upstream", self.origin)
        self.git("fetch", "-q", "upstream")
        n = int(self.env["GIT_CONFIG_COUNT"])
        no_guess = {
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "checkout.guess",
            f"GIT_CONFIG_VALUE_{n}": "false",
        }
        code, out = self.wl("up", env=no_guess)
        self.assertEqual((code, out[-1]), (0, "w on main"))
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "main@{u}"), "origin/main")

    def test_leaving_landed_workline_never_rewinds_main_when_post_checkout_hook_fails(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main")
        self.git("push", "-q", "origin", "--delete", "w")
        origin_main = self.git("rev-parse", "origin/main")
        env = self.failing_hook("post-checkout")
        self.assertEqual(self.wl("up", env=env), (1, ["w blocked"]))
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.git("rev-parse", "main"), origin_main)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_dirty_diverged_reset_is_refused_unless_bin(self):
        self.git("push", "-q", "-u", "origin", "w")
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Say c", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        head = self.commit("f", "b\n", "Say b")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")
        self.assertEqual(self.wl("up", "--apply"), (1, ["dirty"]))
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.wl("up", "--apply", env={"BIN": "1"})[0], 0)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_unmerged_work_shows_its_diff_stat_even_when_it_conflicts(self):
        self.git("push", "-q", "-u", "origin", "w")
        self.commit("f", "b\n", "Say b")
        self.git("push", "-q", "origin", "--delete", "w")
        self.git("switch", "-q", "main")
        self.commit("f", "c\n", "Say c")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        code, out = self.wl("up")
        self.assertEqual((code, out[-1]), (1, "w unmerged"))
        self.assertIn("1 file changed", out[-2])

    def test_joining_goes_from_main_and_says_what_blocks_it_elsewhere(self):
        self.git("push", "-q", "origin", "main:v")
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.wl("up", "v"), (1, ["w checked out, switch to main to join v"]))
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("up", "v"), (0, ["v joined"]))
        self.assertEqual(self.git("branch", "--show-current"), "v")

    def test_a_blocked_fast_forward_fails_and_says_why(self):
        self.git("push", "-q", "-u", "origin", "w")
        other = self.other()
        with open(os.path.join(other, "g"), "w") as f:
            f.write("g\n")
        self.git("add", "g", cwd=other)
        self.git("commit", "-q", "-m", "Add g", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(self.wl("up"), (1, ["w blocked"]))
        self.assertIn("would be overwritten", self.stderr)

    def test_a_landed_workline_returns_to_main(self):
        self.assertEqual(self.wl("up"), (0, ["no origin/w"]))
        self.git("push", "-q", "-u", "origin", "w")
        said = self.git("log", "-1", "--format=%h %s", self.commit("f", "b\n", "Say b [w]"))
        self.git("push", "-q", "origin", "w:main")
        self.assertEqual(self.wl("up"), (0, ["w ahead of origin/w, push it"]))
        self.git("push", "-q", "origin", "--delete", "w")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("c\n")
        self.assertEqual(self.wl("up"), (0, [said, "w on main"]))
        self.assertEqual(self.git("branch", "--show-current"), "main")
        with open(os.path.join(self.repo, "f")) as f:
            self.assertEqual(f.read(), "c\n")

    def test_a_landed_workline_stops_when_carrying_would_overwrite_local_changes(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main")
        self.git("push", "-q", "origin", "--delete", "w")
        other = self.other("main")
        with open(os.path.join(other, "f"), "w") as f:
            f.write("d\n")
        self.git("commit", "-q", "-am", "Say d", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("c\n")
        old_main = self.git("rev-parse", "main")
        self.assertEqual(self.wl("up"), (1, ["w blocked"]))
        self.assertIn("would be overwritten", self.stderr)
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.assertEqual(self.git("rev-parse", "main"), old_main)
        self.git("checkout", "f")
        code, out = self.wl("up")
        came = self.git("log", "--reverse", "--format=%h %s", f"{old_main}..main").splitlines()
        self.assertEqual((code, out), (0, [*came, "w on main"]))
        self.assertEqual(len(came), 2)

    def test_a_landed_workline_stays_where_main_does_not_fast_forward(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main")
        self.git("push", "-q", "origin", "--delete", "w")
        self.git("switch", "-q", "main")
        self.commit("g", "g\n", "Main g")
        self.git("switch", "-q", "w")
        self.assertEqual(self.wl("up"), (1, ["main blocked"]))
        self.assertEqual(self.git("branch", "--show-current"), "w")

    def test_joining_says_what_keeps_it_on_main(self):
        self.git("push", "-q", "origin", "main:v")
        self.git("switch", "-q", "-c", "u")
        self.commit("g", "g\n", "Add g [u]")
        self.git("push", "-q", "origin", "u:v")
        self.git("switch", "-q", "main")
        self.git("branch", "-q", "-D", "u")
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(self.wl("up", "v"), (1, ["v blocked"]))
        os.remove(os.path.join(self.repo, "g"))
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("c\n")
        self.assertEqual(self.wl("up", "v"), (1, ["main dirty, commit or reset to join v"]))
        self.git("checkout", "f")
        self.git("branch", "-q", "v", "main")
        self.git("switch", "-q", "v")
        self.commit("h", "h\n", "Add h [v]")
        self.git("switch", "-q", "main")
        self.assertEqual(
            self.wl("up", "v"), (1, ["v has local commits, branch switches to it"])
        )
        code, out = self.wl("up", "v", "--json")
        self.assertEqual((code, json.loads(out[0])["outcome"]), (1, "blocked"))

    def test_an_unborn_branch_has_nothing_to_follow(self):
        self.git("switch", "-q", "--orphan", "v")
        self.assertEqual(self.wl("up"), (0, ["-"]))


class UpUpstream(SandboxCase):
    """up --upstream syncs origin's main from its parent on GitHub before fetching."""

    gh = FORK_GH

    def parent_commit(self):
        """A commit on the parent's main, which origin's main lacks."""
        other = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Main m", cwd=other)
        with open(os.path.join(self.dir, "bin", "upstream"), "w") as f:
            f.write(other)
        tip = self.git("rev-parse", "HEAD", cwd=other)
        self.fork(tip)
        return tip

    def test_it_syncs_a_forks_main_and_skips_a_sync_with_nothing_to_do(self):
        tip = self.parent_commit()
        self.git("switch", "-q", "main")
        self.assertEqual(
            self.wl("up", env={"UPSTREAM": "1"}), (0, [f"{tip[:7]} Main m", "main up"])
        )
        self.assertIn("o/r repo sync c/r --branch main", self.calls())
        self.assertEqual(self.git("rev-parse", "main"), tip)
        os.remove(os.path.join(self.dir, "bin", "calls"))
        self.assertEqual(self.wl("up", "--upstream"), (0, ["-"]))
        self.assertFalse(any(" repo sync " in c for c in self.calls()))

    def test_a_workline_notes_only_a_sync(self):
        self.git("push", "-q", "-u", "origin", "w")
        tip = self.parent_commit()
        self.assertEqual(self.wl("up", "--upstream"), (0, ["origin/main synced"]))
        self.assertEqual(self.git("rev-parse", "origin/main"), tip)
        self.assertEqual(self.wl("up", "--upstream"), (0, ["-"]))
        self.git("commit", "-q", "--allow-empty", "-m", "Fork m", cwd=self.other("main"))
        self.git("push", "-q", "origin", "main", cwd=self.other("main"))
        self.assertEqual(self.wl("up", "--upstream"), (0, ["-"]))

    def test_it_says_why_it_cannot_sync(self):
        self.assertEqual(
            self.wl("up", "--upstream", env={"GH": "0"}),
            (1, ["up needs gh to sync the fork, drop GH=0"]),
        )
        self.fork("1" * 40)
        self.assertEqual(
            self.wl("up", "--upstream", env={"FAILS": "repo sync", "SAYS": "diverged"}),
            (1, ["diverged"]),
        )
        self.assertEqual(
            self.wl("up", "--upstream", env={"FAILS": "repo sync"}), (1, ["gh failed"])
        )


class Reset(SandboxCase):
    """reset lists what it would discard, and discards it on --apply."""

    def test_lists_then_discards(self):
        self.assertEqual(self.wl("reset", "--apply"), (0, ["-"]))
        with open(os.path.join(self.repo, "new"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(self.wl("reset"), (0, ["?? new", "reset (dry-run)"]))
        self.assertEqual(self.wl("reset", "--apply"), (0, ["reset"]))
        self.assertEqual(self.wl("reset"), (0, ["-"]))

    def test_apply_exits_1_when_git_cannot_discard_a_path(self):
        ro = os.path.join(self.repo, "ro")
        os.makedirs(ro)
        with open(os.path.join(ro, "x"), "w") as f:
            f.write("x\n")
        os.chmod(ro, 0o555)
        self.addCleanup(lambda: os.chmod(ro, 0o755))
        self.assertEqual(self.wl("reset", "--apply"), (1, ["reset failed"]))
        self.assertTrue(os.path.exists(os.path.join(ro, "x")))


class Treeat(SandboxCase):
    """treeat detaches HEAD at the commit a line of tips names."""

    def test_detaches_at_the_tip_of_a_clean_or_dirty_tips_line(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        span = f"{self.git('rev-parse', '--short=10', 'main')}..{tip[:10]}"
        clean, dirty = f"{span} unpushed", f"{span} dirty unpushed"
        self.assertEqual(self.wl("tips"), (0, [clean]))
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("c\n")
        self.assertEqual(self.wl("tips"), (0, [dirty]))
        self.git("checkout", "f")
        for line, note in ((clean, ""), (dirty, " (manifest dirty)")):
            with self.subTest(line):
                self.git("switch", "-q", "main")
                self.assertEqual(self.wl("treeat", "--tip", line), (0, [tip[:10] + note]))
                self.assertEqual(self.git("rev-parse", "HEAD"), tip)
                self.assertEqual(self.git("branch", "--show-current"), "")

    def test_refuses_a_line_it_cannot_detach_at(self):
        tip = self.commit("g", "g\n", "Add g [w]")[:10]
        self.assertEqual(self.wl("treeat", "--tip", tip), (0, ["-"]))
        self.git("switch", "-q", "main")
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(self.wl("treeat", "--tip", tip), (1, [f"{tip} blocked"]))
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("c\n")
        self.assertEqual(self.wl("treeat"), (1, ["tip is required"]))
        for line, said in (
            (f"{tip}\n{tip}", "duplicate entry"),
            (f"{tip} pushed", f"bad tip: {tip} pushed"),
            ("0123456789", "0123456789 not found"),
            (tip, "dirty"),
        ):
            with self.subTest(line):
                self.assertEqual(self.wl("treeat", "--tip", line), (1, [said]))
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "gone"))
        self.assertEqual(self.wl("treeat", "--tip", "0123456789"), (1, ["fetch failed"]))
        self.assertEqual(self.git("branch", "--show-current"), "main")


class Branch(SandboxCase):
    """branch switches to a workline, tracking origin's, and says why it would not."""

    def test_a_blocked_switch_says_why(self):
        self.commit("f", "b\n", "Say b")
        self.git("switch", "-q", "main")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("c\n")
        self.assertEqual(self.wl("branch", "w"), (1, ["w blocked"]))
        self.assertIn("would be overwritten", self.stderr)
        self.assertNotIn("already exists", self.stderr)

    def test_a_workline_only_origin_has_is_tracked(self):
        self.git("push", "-q", "origin", "main:v", cwd=self.other("main"))
        self.assertEqual(self.wl("branch", "v"), (0, ["v"]))
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "v@{u}"), "origin/v")

    def test_branch_does_not_fall_back_to_origin_main_when_dirty_blocks_origin_branch(self):
        other = self.other("main")
        with open(os.path.join(other, "f"), "w") as f:
            f.write("from v\n")
        self.git("commit", "-q", "-am", "Say v", cwd=other)
        self.git("push", "-q", "origin", "HEAD:refs/heads/v", cwd=other)
        self.git("fetch", "-q", "origin")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("local dirty\n")
        self.assertEqual(self.wl("branch", "v"), (1, ["v blocked"]))
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.assertEqual(self.git("branch", "--list", "v"), "")

    def test_branch_opens_nothing_when_origin_fails_to_give_what_it_has(self):
        self.git("push", "-q", "origin", "main:v", cwd=self.other("main"))
        for args in (("v",), ("--remote", "v"), ("new",)):
            with self.subTest(args):
                env = self.failing_git("fetch --prune")
                self.assertEqual(self.wl("branch", *args, env=env), (1, ["fetch failed"]))
                self.assertEqual(self.git("branch", "--show-current"), "w")

    def test_branch_keeps_offline_new_branch_and_fetches_before_wiping_under_bin(self):
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "offline"))
        self.assertEqual(self.wl("branch", "off"), (0, ["off"]))
        self.assertEqual(self.git("branch", "--show-current"), "off")
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("keep me\n")
        self.assertEqual(self.wl("branch", "nope", env={"BIN": "1"}), (1, ["no origin/main"]))
        with open(os.path.join(self.repo, "f")) as f:
            self.assertEqual(f.read(), "keep me\n")

    def test_a_failing_post_checkout_hook_is_not_silent(self):
        env = {**self.failing_hook("post-checkout"), "GH": "0"}
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(
            self.wl("close", "--no-merge", "--apply", env=env), (1, ["main blocked"])
        )
        self.assertEqual(self.wl("branch", "w", env=env), (1, ["w blocked"]))

    def test_a_name_a_tag_cannot_carry_is_refused(self):
        self.assertEqual(
            self.wl("branch", "feat/login"), (1, ["feat/login not a workline name"])
        )
        self.git("switch", "-q", "-c", "Login")
        self.commit("f", "b\n", "Say b")
        for step in (("push",), ("ready", "--no-gh"), ("sign",)):
            with self.subTest(step):
                self.assertEqual(self.wl(*step), (1, ["Login not a workline name"]))


class Sign(SandboxCase):
    """sign re-signs the workline from its first unsigned commit, never pushing."""

    def test_nothing_to_sign_on_main_or_a_signed_workline_and_detached_is_refused(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("sign"), (0, ["-"]))
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("sign"), (0, ["-"]))
        self.git("switch", "-q", "--detach", "HEAD")
        self.assertEqual(self.wl("sign"), (1, ["detached"]))

    def test_lists_and_signs_from_first_unsigned_commit(self):
        kept = self.commit("f", "b\n", "Keep signed [w]")
        bad = self.commit("g", "g\n", "Unsigned [w]", "--no-gpg-sign")
        after = self.commit("h", "h\n", "Signed after [w]")
        head = self.git("rev-parse", "HEAD")

        code, out = self.wl("sign")
        self.assertEqual(code, 0)
        self.assertEqual(len(out), 3)
        self.assertRegex(out[0], rf"^{bad[:7]} N Unsigned \[w\]$")
        self.assertRegex(out[1], rf"^{after[:7]} G Signed after \[w\]$")
        self.assertEqual(out[2], "w signed (dry-run)")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

        self.assertEqual(self.wl("sign", env={"APPLY": "1"}), (0, ["w signed"]))
        self.assertEqual(self.git("rev-parse", "HEAD~2"), kept)
        self.assertEqual(
            self.git("log", "--reverse", "--format=%s %G?", "origin/main..HEAD").splitlines(),
            ["Keep signed [w] G", "Unsigned [w] G", "Signed after [w] G"],
        )

    def test_a_signing_failure_says_why(self):
        self.commit("f", "b\n", "Unsigned [w]", "--no-gpg-sign")
        os.remove(os.path.join(self.dir, "key"))
        self.assertEqual(self.wl("sign", "--apply"), (1, ["w not rebased"]))
        self.assertIn("failed to write commit object", self.stderr)

    def test_dirty_refused_unless_bin_and_local_skips_fetch(self):
        self.commit("f", "b\n", "Unsigned [w]", "--no-gpg-sign")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")
        self.assertEqual(self.wl("sign", "--apply"), (1, ["dirty"]))
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "missing"))
        self.assertEqual(
            self.wl("sign", "--local", "--apply", env={"BIN": "1"}), (0, ["w signed"])
        )
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("log", "--format=%G?", "origin/main..HEAD"), "G")

    def test_orphan_branch_unsigned_root_reports_no_merge_base(self):
        self.git("switch", "-q", "--orphan", "alone")
        self.commit("a", "a\n", "Alone [alone]", "--no-gpg-sign")
        self.assertEqual(self.wl("sign", "--local"), (1, ["no merge base"]))


class Rebase(SandboxCase):
    """rebase replays the workline onto origin/<w> and then onto origin/main."""

    def commit_in(self, repo, name, text, message):
        with open(os.path.join(repo, name), "w") as f:
            f.write(text)
        self.git("add", name, cwd=repo)
        self.git("commit", "-q", "-m", message, cwd=repo)
        return self.git("rev-parse", "HEAD", cwd=repo)

    def test_nothing_to_do_on_main_or_up_to_date_and_detached_is_refused(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("rebase"), (0, ["-"]))
        self.assertEqual(self.wl("rebase", "--onto", "branch"), (1, ["no origin/w"]))
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("rebase"), (0, ["-"]))
        self.git("switch", "-q", "--detach", "HEAD")
        self.assertEqual(self.wl("rebase"), (1, ["detached"]))

    def test_fast_forwards_onto_origin_branch(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        other = self.other()
        tip = self.commit_in(other, "g", "g\n", "Add g [w]")
        self.git("push", "-q", "origin", "w", cwd=other)

        self.assertEqual(
            self.wl("rebase", "--onto", "branch"),
            (0, [f"origin {tip[:7]} Add g [w]", "w up (dry-run)"]),
        )
        self.assertEqual(
            self.wl("rebase", "--onto", "branch", "--apply"),
            (0, ["w up"]),
        )
        self.assertEqual(self.git("rev-parse", "HEAD"), tip)
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), tip)

    def test_rebases_onto_origin_main_and_local_skips_fetch(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("switch", "-q", "main")
        main_tip = self.commit("g", "g\n", "Main move")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")

        self.assertEqual(
            self.wl("rebase"),
            (0, ["w rebased onto origin/main (dry-run)"]),
        )
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "missing"))
        self.assertEqual(
            self.wl("rebase", "--local", env={"APPLY": "1"}),
            (0, ["w rebased onto origin/main"]),
        )
        self.assertEqual(self.git("rev-parse", "HEAD~"), main_tip)

    def test_diverged_branch_then_main_saves_lease_and_honors_onto_branch(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")

        other = self.other()
        origin_tip = self.commit_in(other, "g", "g\n", "Origin g [w]")
        self.git("push", "-q", "origin", "w", cwd=other)

        self.commit("h", "h\n", "Local h [w]")

        main_clone = self.other("main")
        self.commit_in(main_clone, "m", "m\n", "Main m")
        self.git("push", "-q", "origin", "main", cwd=main_clone)

        code, out = self.wl("rebase", "--onto", "branch")
        self.assertEqual(code, 0)
        self.assertEqual(out[-1], "w rebased onto origin/w (dry-run)")

        code, out = self.wl("rebase")
        self.assertEqual(code, 0)
        self.assertRegex(out[0], r"^origin [0-9a-f]+ Origin g \[w\]$")
        self.assertRegex(out[1], r"^local [0-9a-f]+ Local h \[w\]$")
        self.assertEqual(out[2], "w rebased onto origin/w (dry-run)")
        self.assertEqual(out[3], "w rebased onto origin/main (dry-run)")

        self.assertEqual(
            self.wl("rebase", "--local", "--apply"),
            (0, ["w rebased onto origin/w", "w rebased onto origin/main"]),
        )
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), origin_tip)
        self.assertEqual(
            self.git("log", "--reverse", "--format=%s", "origin/main..HEAD").splitlines(),
            ["Say b [w]", "Origin g [w]", "Local h [w]"],
        )

    def test_a_diverged_branch_on_main_leaves_main_out_of_the_replay(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        main_clone = self.other("main")
        self.commit_in(main_clone, "m", "m\n", "Main m")
        self.git("push", "-q", "origin", "main", cwd=main_clone)
        self.git("fetch", "-q")
        self.assertEqual(self.wl("rebase", "--local", "--apply")[0], 0)

        other = self.other()
        self.commit_in(other, "g", "g\n", "Origin g [w]")
        self.git("push", "-q", "origin", "w", cwd=other)

        code, out = self.wl("rebase")
        self.assertEqual(code, 0)
        self.assertRegex(out[0], r"^origin [0-9a-f]+ Origin g \[w\]$")
        self.assertRegex(out[1], r"^origin [0-9a-f]+ Say b \[w\]$")
        self.assertRegex(out[2], r"^local [0-9a-f]+ Say b \[w\]$")
        self.assertEqual(
            out[3:],
            ["w rebased onto origin/w (dry-run)", "w rebased onto origin/main (dry-run)"],
        )
        self.assertEqual(
            self.wl("rebase", "--local", "--apply"),
            (0, ["w rebased onto origin/w", "w rebased onto origin/main"]),
        )
        self.assertEqual(
            self.git("log", "--reverse", "--format=%s", "origin/main..HEAD").splitlines(),
            ["Say b [w]", "Origin g [w]"],
        )

    def test_a_replay_onto_origin_branch_git_refuses_stops_there(self):
        self.git("push", "-q", "-u", "origin", "w")
        other = self.other()
        self.commit_in(other, "g", "g\n", "Add g [w]")
        self.git("push", "-q", "origin", "w", cwd=other)
        self.git("fetch", "-q", "origin")
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(self.wl("rebase", "--apply"), (1, ["w blocked"]))
        os.remove(os.path.join(self.repo, "g"))
        self.commit("g", "h\n", "Add h [w]")
        self.assertEqual(self.wl("rebase", "--apply"), (1, ["w conflicts, rebase by hand"]))

    def test_unrelated_histories_and_unborn_branch_are_handled_cleanly(self):
        self.git("switch", "-q", "--orphan", "unborn")
        self.assertEqual(self.wl("rebase", "--local"), (0, ["-"]))
        self.commit("a", "a\n", "Orphan local [unborn]")
        other = self.other("main")
        self.git("switch", "-q", "--orphan", "unborn", cwd=other)
        self.commit_in(other, "b", "b\n", "Orphan remote [unborn]")
        self.git("push", "-q", "origin", "unborn", cwd=other)
        self.assertEqual(
            self.wl("rebase"), (1, ["unborn shares no history with origin/unborn"])
        )
        self.assertEqual(
            self.wl("rebase", "--apply"), (1, ["unborn shares no history with origin/unborn"])
        )

    def test_conflicts_abort_cleanly_and_dirty_refused_unless_bin(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("switch", "-q", "main")
        self.commit("f", "c\n", "Main c")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        head = self.git("rev-parse", "HEAD")

        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")
        self.assertEqual(self.wl("rebase", "--apply"), (1, ["dirty"]))

        self.assertEqual(
            self.wl("rebase", "--apply", env={"BIN": "1"}),
            (1, ["w conflicts, rebase by hand"]),
        )
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".git", "rebase-merge")))


if __name__ == "__main__":
    unittest.main()
