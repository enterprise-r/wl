"""Tests for GH=0, LOCAL=1, and environment-variable modes."""

import os
import unittest

from tests.fixture import PR_OPEN_GH, Workline
from wl.commands import COMMANDS


class NoGh(Workline):
    """GH=0 runs the steps on git alone: gh is never called."""

    gh = """#!/bin/sh
echo "$*" >>"$(dirname "$0")/calls"
exit 1
"""

    def setUp(self):
        super().setUp()
        self.env["GH"] = "0"

    def wl(self, *args, env=None):
        got = super().wl(*args, env=env)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bin", "calls")))
        return got

    def push(self):
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/mani/up/w", "origin/w")

    def test_ready_folds_tags_and_pushes(self):
        first = self.commit("f", "b\n", "Say b [#3]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.push()
        self.assertEqual(self.wl("ready")[1][-1], "w ready (dry-run)")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"))
        self.assertEqual(
            self.git("log", "--format=%s %G?", "origin/main..origin/w"), "Say b [w #3] G"
        )

    def test_ready_folds_an_amend_without_git_output(self):
        self.commit("f", "b\n", "Say b")
        self.git("commit", "-q", "--allow-empty", "-m", "amend! Say b", "-m", "Say b better")
        self.push()
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"))
        self.assertNotIn("detached HEAD", "\n".join(out))

    def test_ready_folds_unpushed_locally_without_pushing(self):
        first = self.commit("f", "b\n", "Say b [#3]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.assertEqual(self.wl("ready")[1][-1], "w ready (dry-run)")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"))
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/w"), "")
        self.assertEqual(
            self.git("log", "--format=%s %G?", "origin/main..HEAD"), "Say b [w #3] G"
        )
        self.assertEqual(self.wl("close", "--apply"), (0, ["w fast-forwarded", "w closed"]))
        self.assertEqual(self.git("log", "-1", "--format=%s", "origin/main"), "Say b [w #3]")

    def test_ready_local_skips_fetch_gh_and_push(self):
        del self.env["GH"]
        first = self.commit("f", "b\n", "Say b [#3]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.push()
        remote_tip = self.git("rev-parse", "origin/w")
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "missing"))
        self.assertEqual(self.wl("ready", "--local")[1][-1], "w ready (dry-run)")
        code, out = self.wl("ready", "--local", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"))
        self.assertEqual(
            self.git("log", "--format=%s %G?", "origin/main..HEAD"), "Say b [w #3] G"
        )
        self.assertEqual(self.git("rev-parse", "origin/w"), remote_tip)

    def test_ready_with_nothing_to_fold_does_nothing(self):
        self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.assertEqual(self.wl("ready", "--apply"), (0, ["-"]))

    def test_close_lands_with_no_pull_request(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.assertEqual(
            self.wl("close"), (0, ["w fast-forwarded (dry-run)", "w closed (dry-run)"])
        )
        self.assertEqual(self.wl("close", "--apply"), (0, ["w fast-forwarded", "w closed"]))
        self.assertEqual(self.git("rev-parse", "origin/main"), tip)
        self.assertEqual(self.git("branch", "--show-current"), "main")

    def test_close_refuses_what_ready_would_still_do(self):
        first = self.commit("f", "b\n", "Say b")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.push()
        code, out = self.wl("close", "--apply")
        self.assertEqual(code, 1)
        self.assertRegex(out[0], r"^[0-9a-f]+ fixup! Say b$")
        self.assertRegex(out[1], r"^tag [0-9a-f]+ Say b$")
        self.assertEqual(out[-1], "w not ready, run ready")
        self.commit("g", "g\n", "Add g [w]", "--no-gpg-sign")
        self.git("push", "-q", "origin", "w")
        self.assertEqual(self.wl("close", "--apply"), (1, ["w unsigned, sign it"]))
        self.assertEqual(self.git("rev-parse", "origin/main"), self.git("rev-parse", "main"))

    def test_pr_refuses(self):
        self.assertEqual(self.wl("pr"), (1, ["pr needs gh, drop GH=0"]))

    def test_the_pull_request_parts_are_skipped(self):
        self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["-"]))
        self.assertEqual(self.wl("status", "--field", "pr", "--json"), (0, ['{"pr": null}']))
        self.assertEqual(self.wl("branches"), (0, ["w"]))
        self.assertEqual(self.wl("close", "--no-merge")[1][-1], "w discarded (dry-run)")

    def test_prune_judges_landed_by_git_alone(self):
        self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.git("push", "-q", "origin", "w:main")
        tip = self.git("rev-parse", "--short", "w")
        self.assertEqual(self.wl("prune"), (0, [f"deleted origin/w at {tip} (dry-run)"]))
        del self.env["GH"]
        self.assertEqual(self.wl("prune", "--local"), (0, ["-"]))

    def test_no_gh_is_the_option_of_gh_0(self):
        del self.env["GH"]
        self.assertEqual(self.wl("status", "--field", "pr", "--no-gh"), (0, ["-"]))

    def test_local_implies_gh_0(self):
        del self.env["GH"]
        self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.assertEqual(self.wl("status", "--field", "pr", "--local"), (0, ["-"]))
        self.assertEqual(self.wl("prune", "--local"), (0, ["-"]))


class EnvModes(Workline):
    """Environment variables select the same modes as CLI options."""

    gh = PR_OPEN_GH

    def test_branch_filters_workline_commands_and_silences_json(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(
            self.wl("status", "--field", "branch", env={"BRANCH": "other"}), (0, [])
        )
        self.assertEqual(
            self.wl("status", "--field", "branch", env={"BRANCH": "other", "JSON": "1"}),
            (0, []),
        )
        self.assertEqual(self.wl("worklog", env={"BRANCH": "other"}), (0, []))
        self.assertEqual(self.wl("worklog", env={"BRANCH": "other", "JSON": "1"}), (0, []))
        self.assertEqual(
            self.wl("status", "--field", "branch", env={"BRANCH": "w"}), (0, ["w"])
        )

    def test_no_command_acts_off_the_branch_asked_for(self):
        with open(os.path.join(self.repo, "new"), "w") as f:
            f.write("untracked\n")
        for name in COMMANDS.keys() - {"branch", "up", "news"}:
            with self.subTest(name):
                self.assertEqual(self.wl(name, env={"BRANCH": "other", "APPLY": "1"}), (0, []))
        self.assertEqual(self.git("status", "--porcelain"), "?? new")

    def test_branch_and_remote_env_on_branch_command(self):
        self.assertEqual(
            self.wl("branch", env={"BRANCH": "missing", "REMOTE": "1"}),
            (0, []),
        )
        self.assertEqual(self.wl("branch", env={"BRANCH": "v"}), (0, ["v"]))
        self.assertEqual(self.git("branch", "--show-current"), "v")

    def test_branch_remote_says_when_origin_cannot_be_reached(self):
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "gone"))
        self.assertEqual(
            self.wl("branch", env={"BRANCH": "v", "REMOTE": "1"}), (1, ["fetch failed"])
        )
        self.assertIn("fatal:", self.stderr)

    def test_up_prints_nothing_where_it_does_not_join(self):
        self.assertEqual(self.wl("up", env={"BRANCH": "other"}), (0, []))
        self.assertEqual(self.wl("up", env={"BRANCH": "other", "JSON": "1"}), (0, []))
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("up", env={"BRANCH": "other"}), (0, []))
        self.assertEqual(self.wl("up"), (0, ["-"]))

    def test_workline_argument_is_the_option_of_branch(self):
        self.assertEqual(self.wl("branch"), (1, ["branch needs a workline"]))
        self.assertEqual(self.wl("branch", "v", env={"BRANCH": "other"}), (0, ["v"]))
        self.assertEqual(self.wl("push", "v")[0], 2)
        self.assertEqual(self.wl("branch", "v", "z")[0], 2)

    def test_local_json_onto_bin_and_merge_env(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(
            self.wl("status", "--field", "branch", env={"JSON": "1"}),
            (0, ['{"branch": "w"}']),
        )
        self.assertEqual(
            self.wl("close", env={"MERGE": "0", "GH": "0"})[1][-1],
            "w discarded (dry-run)",
        )
        self.git("switch", "-q", "main")
        self.commit("m", "m\n", "Main m")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        self.assertEqual(
            self.wl("rebase", env={"ONTO": "branch", "LOCAL": "1"}),
            (0, ["-"]),
        )
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")
        self.assertEqual(
            self.wl("rebase", env={"LOCAL": "1", "BIN": "1", "APPLY": "1"}),
            (0, ["w rebased onto origin/main"]),
        )

    def test_a_mode_a_command_does_not_take_is_refused(self):
        self.commit("f", "b\n", "Say b [w]")
        for mode in ("LOCAL", "JSON"):
            self.assertEqual(self.wl("push", env={mode: "1"}), (2, []))
            self.assertIn(f"push takes no {mode}=1", self.stderr)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/w"), "")

    def test_pr_env_modes_draft_and_all(self):
        self.commit("g", "g\n", "Add g [w]")
        self.git("push", "-q", "-u", "origin", "w")
        code, out = self.wl(
            "pr",
            "--closes",
            "12,13",
            env={"DRAFT": "0", "ALL": "1"},
        )
        self.assertEqual(code, 0)
        self.assertIn("Closes #12", out)
        self.assertIn("Closes #13", out)
        self.assertEqual(out[-1], "w opened for review (dry-run)")


if __name__ == "__main__":
    unittest.main()
