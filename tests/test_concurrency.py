"""Adversarial concurrency and state-transition tests against real temporary bare remotes."""

import json
import os
import shutil
import signal
import subprocess
import sys
import textwrap
import time
import unittest

from tests.fixture import LANDING_GH, STEP_GH, WL, SandboxCase, check_run
from tests.test_graft import GRAFT_GH

REAL_GIT = shutil.which("git")
SLEEP_BIN = shutil.which("sleep")

# A git that runs its body, Python over args, unless it is called by git itself.
SHIM = """#!{python}
import os, subprocess, sys

REAL_GIT = {real!r}
args = sys.argv[1:]
if not os.environ.get("WL_IN_GIT"):
    os.environ["WL_IN_GIT"] = "1"
{body}
os.execv(REAL_GIT, [REAL_GIT, *args])
"""

# Runs the shell hook $WL_AFTER_FETCH once, after the first fetch succeeds.
AFTER_FETCH = """
hook = os.environ.get("WL_AFTER_FETCH")
marker = os.environ.get("WL_AFTER_FETCH_DONE")
if hook and marker and "fetch" in args and not os.path.exists(marker):
    p = subprocess.run([REAL_GIT, *args])
    if p.returncode == 0:
        open(marker, "w").close()
        subprocess.run(["/bin/sh", "-c", hook], check=True)
    sys.exit(p.returncode)
"""


class ConcurrencyCase(SandboxCase):
    """Multi-clone helpers with real bare remotes."""

    def clone_on(self, name, branch="w"):
        path = os.path.join(self.dir, name)
        self.git("clone", "-q", "-b", branch, self.origin, path, cwd=self.dir)
        return path

    def commit_in(self, repo, filename, text, message, *args):
        with open(os.path.join(repo, filename), "w") as f:
            f.write(text)
        self.git("add", filename, cwd=repo)
        self.git("commit", "-q", *args, "-m", message, cwd=repo)
        return self.git("rev-parse", "HEAD", cwd=repo)

    def wl_in(self, repo, *args, env=None):
        p = subprocess.run(
            [WL, *args],
            cwd=repo,
            env={**self.env, **(env or {})},
            check=False,
            capture_output=True,
            text=True,
        )
        self.stderr = p.stderr
        return p.returncode, p.stdout.strip().splitlines()

    def install_shim(self, body):
        shim = os.path.join(self.dir, "bin", "git")
        with open(shim, "w") as f:
            body = textwrap.indent(textwrap.dedent(body), "    ")
            f.write(SHIM.format(python=sys.executable, real=REAL_GIT, body=body))
        os.chmod(shim, 0o755)

    def install_race_shim(self):
        self.install_shim(AFTER_FETCH)


class ParallelRewrites(ConcurrencyCase):
    """Two developers rewriting the same workline simultaneously, sequentially and in parallel."""

    def test_sequential_rewrites_by_two_developers_never_overwrite(self):
        self.commit("f", "b\n", "Base [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob")
        self.assertEqual(self.wl_in(bob, "up")[0], 0)

        self.commit("alice", "a\n", "Alice work [w]")
        self.git("commit", "-q", "--amend", "-m", "Alice rewritten [w]")
        alice_tip = self.git("rev-parse", "HEAD")
        self.assertEqual(self.wl("push")[0], 0)

        self.commit_in(bob, "bob", "b\n", "Bob work [w]")
        self.git("commit", "-q", "--amend", "-m", "Bob rewritten [w]", cwd=bob)
        code, out = self.wl_in(bob, "push", "--apply")
        self.assertEqual(code, 1)
        self.assertEqual(out[-1], self.refused("moved on origin since up"))
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), alice_tip)

        self.assertEqual(self.wl_in(bob, "rebase", "--apply")[0], 0)
        self.assertEqual(self.wl_in(bob, "push")[0], 0)
        subjects = self.git(
            "log", "--reverse", "--format=%s", "main..w", cwd=self.origin
        ).splitlines()
        self.assertEqual(subjects, ["Base [w]", "Alice rewritten [w]", "Bob rewritten [w]"])

    def test_true_parallel_rewrites_preserve_winner_and_loser_recovers(self):
        self.commit("f", "b\n", "Base [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob")
        self.assertEqual(self.wl_in(bob, "up")[0], 0)

        self.commit("alice", "a\n", "Alice [w]")
        self.git("rebase", "-q", "--no-ff", "origin/main")
        self.commit_in(bob, "bob", "b\n", "Bob [w]")
        self.git("rebase", "-q", "--no-ff", "origin/main", cwd=bob)

        p_alice = subprocess.Popen(
            [WL, "push", "--apply"],
            cwd=self.repo,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        p_bob = subprocess.Popen(
            [WL, "push", "--apply"],
            cwd=bob,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        a_out, a_err = p_alice.communicate(timeout=30)
        b_out, b_err = p_bob.communicate(timeout=30)

        self.assertEqual(
            sorted([p_alice.returncode, p_bob.returncode]),
            [0, 1],
            f"alice=({p_alice.returncode}, {a_out!r}, {a_err!r}) "
            f"bob=({p_bob.returncode}, {b_out!r}, {b_err!r})",
        )
        loser = bob if p_alice.returncode == 0 else self.repo
        winner_file = "alice" if p_alice.returncode == 0 else "bob"
        self.assertIn(winner_file, self.git("ls-tree", "--name-only", "w", cwd=self.origin))
        rc, out = self.wl_in(loser, "rebase", "--apply")
        self.assertEqual(rc, 0, out)
        rc, out = self.wl_in(loser, "push")
        self.assertEqual(rc, 0, out)
        files = self.git("ls-tree", "--name-only", "w", cwd=self.origin).splitlines()
        self.assertIn("alice", files)
        self.assertIn("bob", files)


class MidFlightRaces(ConcurrencyCase):
    """Remote updates landing between fetch and push / push --delete."""

    gh = LANDING_GH

    def setUp(self):
        super().setUp()
        self.install_race_shim()

    def race_env(self, shell_cmd):
        marker = os.path.join(self.dir, "race-done")
        if os.path.exists(marker):
            os.remove(marker)
        return {"WL_AFTER_FETCH": shell_cmd, "WL_AFTER_FETCH_DONE": marker}

    def test_remote_update_between_fetch_and_ff_push_rejected_without_pull_advice(self):
        self.commit("f", "b\n", "Base [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob")
        bob_sha = self.commit_in(bob, "bob", "b\n", "Bob [w]")
        self.commit("alice", "a\n", "Alice [w]")

        env = self.race_env(f'"{REAL_GIT}" -C "{bob}" push -q origin w')
        self.assertEqual(self.wl("push", env=env), (1, ["push failed"]))
        self.assertIn("rejected", self.stderr)
        self.assertNotIn("git pull", self.stderr)
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), bob_sha)

        self.assertEqual(self.wl("rebase", "--apply")[0], 0)
        self.assertEqual(self.wl("push")[0], 0)
        files = self.git("ls-tree", "--name-only", "w", cwd=self.origin).splitlines()
        self.assertEqual(sorted(files), ["alice", "bob", "f"])

    def test_remote_update_between_fetch_and_lease_push_rejected(self):
        self.commit("f", "b\n", "Base [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob")
        bob_sha = self.commit_in(bob, "bob", "b\n", "Bob [w]")
        self.git("commit", "-q", "--amend", "-m", "Base edited [w]")

        env = self.race_env(f'"{REAL_GIT}" -C "{bob}" push -q origin w')
        self.assertEqual(self.wl("push", "--apply", env=env), (1, ["push failed"]))
        self.assertIn("rejected", self.stderr)
        self.assertNotIn("git pull", self.stderr)
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), bob_sha)

    def test_remote_update_between_fetch_and_undo_push_rejected(self):
        self.commit("f", "b\n", "Base [w]")
        self.assertEqual(self.wl("push")[0], 0)
        tip = self.commit("g", "c\n", "Mine [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob")
        bob_sha = self.commit_in(bob, "bob", "b\n", "Bob [w]")

        env = self.race_env(f'"{REAL_GIT}" -C "{bob}" push -q origin w')
        self.assertEqual(self.wl("undo", "--apply", env=env)[1][-1], "push failed")
        self.assertIn("rejected", self.stderr)
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), bob_sha)
        self.assertEqual(self.git("rev-parse", "w"), tip)
        self.assertEqual(self.wl("undo", "--apply"), (1, ["origin/w moved since push"]))

    def test_remote_update_between_fetch_and_ready_push_rejected(self):
        first = self.commit("f", "b\n", "Base [w]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob")
        bob_sha = self.commit_in(bob, "bob", "b\n", "Bob [w]")

        env = self.race_env(f'"{REAL_GIT}" -C "{bob}" push -q origin w')
        code, out = self.wl("ready", "--no-gh", "--apply", env=env)
        self.assertEqual((code, out[-1]), (1, "push failed"))
        self.assertIn("rejected", self.stderr)
        self.assertNotIn("git pull", self.stderr)
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), bob_sha)

    def test_remote_main_update_between_fetch_and_close_land_rejected(self):
        self.commit("f", "b\n", "Base [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob", "main")
        bob_main = self.commit_in(bob, "m", "m\n", "Bob main")

        env = self.race_env(f'"{REAL_GIT}" -C "{bob}" push -q origin main')
        self.assertEqual(self.wl("close", "--no-gh", "--apply", env=env), (1, ["push failed"]))
        self.assertIn("rejected", self.stderr)
        self.assertNotIn("git pull", self.stderr)
        self.assertEqual(self.git("rev-parse", "refs/heads/main", cwd=self.origin), bob_main)
        self.assertEqual(self.git("branch", "--show-current"), "w")

    def test_remote_workline_update_between_fetch_and_close_apply_delete_preserved_by_cas(
        self,
    ):
        tip = self.commit("f", "b\n", "Base [w]")
        self.assertEqual(self.wl("push")[0], 0)
        pr = {
            "number": 5,
            "url": "https://github.com/o/r/pull/5",
            "headRefOid": tip,
            "baseRefName": "main",
            "isDraft": False,
            "latestReviews": [],
            "reviewDecision": "",
            "reviews": [],
            "isCrossRepository": False,
            "statusCheckRollup": [check_run("test")],
            "updatedAt": "2026-01-01T00:00:00Z",
            "closingIssuesReferences": [],
        }
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([pr], f)
        bob = self.clone_on("bob")
        bob_sha = self.commit_in(bob, "late", "late\n", "Late [w]")

        env = self.race_env(f'"{REAL_GIT}" -C "{bob}" push -q origin w')
        code, out = self.wl("close", "--apply", env=env)
        self.assertEqual(code, 1)
        self.assertTrue(any("origin/w not deleted:" in line for line in out), out)
        self.assertEqual(self.git("rev-parse", "refs/heads/main", cwd=self.origin), tip)
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), bob_sha)

    def test_remote_workline_update_between_fetch_and_close_delete_preserved_by_cas(self):
        self.commit("f", "b\n", "Base [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main")
        bob = self.clone_on("bob")
        bob_sha = self.commit_in(bob, "bob", "b\n", "Bob new [w]")

        env = self.race_env(f'"{REAL_GIT}" -C "{bob}" push -q origin w')
        code, out = self.wl("close", "--no-gh", env=env)
        self.assertEqual(code, 1)
        self.assertTrue(any("origin/w not deleted:" in line for line in out), out)
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), bob_sha)

    def test_remote_workline_update_between_fetch_and_prune_delete_preserved_by_cas(self):
        self.commit("f", "b\n", "Base [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main")
        bob = self.clone_on("bob")
        bob_sha = self.commit_in(bob, "bob", "b\n", "Bob new [w]")
        self.git("switch", "-q", "main")

        env = self.race_env(f'"{REAL_GIT}" -C "{bob}" push -q origin w')
        code, out = self.wl("prune", "--no-gh", "--apply", env=env)
        self.assertEqual(code, 1)
        self.assertTrue(any("origin/w not deleted:" in line for line in out), out)
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), bob_sha)

    def test_remote_delete_between_fetch_and_prune_cleans_stale_tracking_ref(self):
        self.commit("f", "b\n", "Base [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main")
        bob = self.clone_on("bob")
        self.git("switch", "-q", "main")

        env = self.race_env(f'"{REAL_GIT}" -C "{bob}" push -q origin --delete w')
        code, out = self.wl("prune", "--no-gh", "--apply", env=env)
        self.assertEqual(code, 0, out)
        self.assertEqual(
            subprocess.run(
                [REAL_GIT, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/w"],
                check=False,
                cwd=self.repo,
                env=self.env,
            ).returncode,
            1,
        )


class StaleLeases(ConcurrencyCase):
    """Stale leases across recreate, rewrite-before-move, paused individual walk, raw push."""

    gh = STEP_GH

    def test_deleted_and_recreated_branch_name_refuses_stale_lease(self):
        self.commit("f", "b\n", "Old [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob", "main")
        self.git("push", "-q", "origin", "--delete", "w", cwd=bob)
        self.git("switch", "-q", "-c", "w", cwd=bob)
        recreated = self.commit_in(bob, "new", "n\n", "Recreated [w]")
        self.git("push", "-q", "origin", "w", cwd=bob)

        self.git("commit", "-q", "--amend", "-m", "Old edited [w]")
        code, out = self.wl("push", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("moved on origin since up")))
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), recreated)

    def test_local_rewrite_before_remote_move_refuses_push(self):
        self.commit("f", "b\n", "Base [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob")
        self.git("commit", "-q", "--amend", "-m", "Alice rewritten [w]")
        bob_sha = self.commit_in(bob, "bob", "b\n", "Bob [w]")
        self.git("push", "-q", "origin", "w", cwd=bob)

        code, out = self.wl("push", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("moved on origin since up")))
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), bob_sha)

    def test_paused_ready_individual_walk_refuses_after_colleague_pushes(self):
        self.commit("f", "b\n", "Say b [w]")
        broken = self.commit("g", "g\n", "Add g, breaks [w]")
        tip = self.commit("h", "h\n", "Add h [w]")
        self.assertEqual(self.wl("push")[0], 0)
        with open(os.path.join(self.dir, "bin", "checked"), "w") as f:
            f.write(tip + "\n")
        code, _ = self.wl("ready", "--individual", "--apply")
        self.assertEqual(code, 1)
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), broken)

        bob = self.clone_on("bob")
        bob_sha = self.commit_in(bob, "bob", "b\n", "Colleague [w]")
        self.git("push", "-q", "origin", "w", cwd=bob)

        code, out = self.wl("ready", "--individual", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("moved on origin since up")))
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), bob_sha)

    def test_missing_lease_after_raw_git_push_refuses_rewrite(self):
        first = self.commit("f", "b\n", "Base [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "origin", "w")
        self.git("commit", "-q", "--amend", "-m", "fixup! Base [w]")
        code, out = self.wl("push", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("never up")))
        code, out = self.wl("ready", "--no-gh", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("never up")))


class ConcurrentFixupsAndFolds(ConcurrencyCase):
    """Concurrent fixup creation and follower rebases across folds."""

    def test_concurrent_fixups_by_two_developers_fold_both(self):
        c1 = self.commit("a", "1\n", "Add a [w]")
        c2 = self.commit("b", "1\n", "Add b [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob")
        self.assertEqual(self.wl_in(bob, "up")[0], 0)

        with open(os.path.join(self.repo, "a"), "w") as f:
            f.write("2\n")
        self.git("add", "a")
        self.assertEqual(self.wl("fixup", c1[:7])[0], 0)
        self.assertEqual(self.wl("push")[0], 0)

        with open(os.path.join(bob, "b"), "w") as f:
            f.write("2\n")
        self.git("add", "b", cwd=bob)
        self.assertEqual(self.wl_in(bob, "fixup", c2[:7])[0], 0)
        self.assertEqual(self.wl_in(bob, "push")[0], 1)
        self.assertEqual(self.wl_in(bob, "rebase", "--onto", "branch", "--apply")[0], 0)
        self.assertEqual(self.wl_in(bob, "push")[0], 0)
        self.assertEqual(self.wl_in(bob, "ready", "--no-gh", "--apply")[0], 0)

        self.assertEqual(self.git("show", "w:a", cwd=self.origin), "2")
        self.assertEqual(self.git("show", "w:b", cwd=self.origin), "2")
        self.assertEqual(
            self.git(
                "log", "--reverse", "--format=%s", "main..w", cwd=self.origin
            ).splitlines(),
            ["Add a [w]", "Add b [w]"],
        )

    def test_follower_rebases_across_leaders_fold_preserving_both(self):
        c1 = self.commit("a", "1\n", "Add a [w]")
        c2 = self.commit("b", "1\n", "Add b [w]")
        self.assertEqual(self.wl("push")[0], 0)
        bob = self.clone_on("bob")
        self.assertEqual(self.wl_in(bob, "up")[0], 0)

        self.commit("a", "2\n", "fixup", f"--fixup={c1}")
        self.assertEqual(self.wl("ready", "--no-gh", "--apply")[0], 0)

        self.commit_in(bob, "b", "2\n", "fixup", f"--fixup={c2}")
        self.commit_in(bob, "c", "1\n", "Add c [w]")

        rc, out = self.wl_in(bob, "rebase", "--onto", "branch", "--apply")
        self.assertEqual(rc, 0, out)
        rc, out = self.wl_in(bob, "ready", "--no-gh", "--apply")
        self.assertEqual(rc, 0, out)

        subjects = self.git(
            "log", "--reverse", "--format=%s", "main..w", cwd=self.origin
        ).splitlines()
        self.assertEqual(subjects, ["Add a [w]", "Add b [w]", "Add c [w]"])
        self.assertEqual(self.git("show", "w:a", cwd=self.origin), "2")
        self.assertEqual(self.git("show", "w:b", cwd=self.origin), "2")
        self.assertEqual(self.git("show", "w:c", cwd=self.origin), "1")


class UnusualStates(ConcurrencyCase):
    """Interrupted rebases, detached HEAD, unborn/orphan branches, worktrees, colliding tags."""

    REBASING = "rebase in progress, finish or abort it"

    def stop_rebase(self, backend):
        """Leave w in a rebase of the backend stopped on a conflict with origin/main."""
        self.commit("f", "b\n", "Say b [w]")
        self.git("switch", "-q", "main")
        self.commit("f", "c\n", "Main c")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        p = subprocess.run(
            [REAL_GIT, "rebase", backend, "origin/main"],
            check=False,
            cwd=self.repo,
            env=self.env,
            capture_output=True,
        )
        self.assertNotEqual(p.returncode, 0)

    def assert_only_inspection_runs(self):
        mutating = (
            ("branch", "main"),
            ("up",),
            ("graft", "3", "x"),
            ("fixup",),
            ("amend",),
            ("squash",),
            ("rebase", "--local"),
            ("reset", "--apply"),
            ("sign", "--local"),
            ("treeat", "--tip", self.git("rev-parse", "--short=10", "main")),
            ("push",),
            ("pr",),
            ("ready", "--local"),
            ("close", "--no-gh"),
            ("prune", "--local"),
        )
        for cmd in mutating:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.wl(*cmd, env={"BIN": "1"}), (1, [self.REBASING]))
        for cmd in (
            ("status", "--local"),
            ("dirty",),
            ("files",),
            ("ds",),
            ("worklog",),
            ("history",),
            ("patch",),
            ("news",),
            ("tips",),
            ("checks",),
            ("branches", "--no-gh"),
        ):
            with self.subTest(readonly=cmd):
                self.assertNotIn(self.REBASING, self.wl(*cmd)[1])

    def test_a_stopped_merge_rebase_lets_only_inspection_run(self):
        self.stop_rebase("--merge")
        self.assert_only_inspection_runs()

    def test_a_stopped_apply_rebase_lets_only_inspection_run(self):
        self.stop_rebase("--apply")
        self.assert_only_inspection_runs()

    def test_stale_rebase_state_on_an_attached_head_blocks_mutating_commands(self):
        for folder in ("rebase-merge", "rebase-apply"):
            with self.subTest(folder=folder):
                stale = os.path.join(self.repo, ".git", folder)
                os.makedirs(stale)
                self.assertEqual(self.wl("reset", "--apply"), (1, [self.REBASING]))
                os.rmdir(stale)

    def test_git_am_in_progress_is_no_rebase(self):
        am_dir = os.path.join(self.repo, ".git", "rebase-apply")
        os.makedirs(am_dir)
        open(os.path.join(am_dir, "applying"), "w").close()
        self.assertEqual(self.wl("reset"), (0, ["-"]))

    def test_branch_checked_out_in_second_worktree_is_never_mutated(self):
        # 1) main in second worktree during up (leave) and close
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main")
        wt_main = os.path.join(self.dir, "wt-main")
        old_main = self.git("rev-parse", "main")
        self.git("worktree", "add", "-q", wt_main, "main")
        self.git("push", "-q", "origin", "--delete", "w")

        self.assertEqual(self.wl("up"), (1, ["w blocked"]))
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.assertEqual(self.git("rev-parse", "main"), old_main)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt_main), old_main)

        self.assertEqual(self.wl("close", "--no-gh"), (1, ["main blocked"]))
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.assertEqual(self.git("rev-parse", "main"), old_main)
        self.git("worktree", "remove", wt_main)

        # 2) target branch v in second worktree during up v (join behind origin/v)
        self.git("switch", "-q", "main")
        self.git("reset", "-q", "--hard", "origin/main")
        self.git("push", "-q", "origin", "main:v")
        self.git("branch", "-q", "v", "main")
        other = self.clone_on("other-v", "v")
        self.commit_in(other, "vfile", "v\n", "Add vfile [v]")
        self.git("push", "-q", "origin", "v", cwd=other)
        wt_v = os.path.join(self.dir, "wt-v")
        old_v = self.git("rev-parse", "v")
        self.git("worktree", "add", "-q", wt_v, "v")
        self.assertEqual(self.wl("up", "v"), (1, ["v blocked"]))
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.git("rev-parse", "v"), old_v)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt_v), old_v)
        self.git("worktree", "remove", wt_v)
        self.assertEqual(self.git("rev-parse", "origin/main"), tip)

    def test_colliding_tags_cannot_shadow_remote_refs(self):
        base = self.git("rev-parse", "origin/main")
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("tag", "origin/w", tip)
        self.assertEqual(self.wl("pr"), (1, ["w not pushed, push it"]))
        self.assertEqual(self.wl("rebase", "--onto", "branch"), (1, ["no origin/w"]))
        self.assertEqual(self.wl("up"), (0, ["no origin/w"]))

        self.assertEqual(self.wl("push")[0], 0)
        self.git("tag", "-f", "origin/w", base)
        self.git("tag", "origin/main", tip)
        self.git("tag", "w", base)
        self.assertEqual(self.wl("pr"), (0, ["- Say b [w]", "#5 updated (dry-run)"]))
        self.assertEqual(self.wl("up"), (0, ["-"]))
        self.assertEqual(self.wl("rebase"), (0, ["-"]))
        self.assertEqual(self.wl("worklog", "--json")[0], 0)
        self.assertEqual(len(json.loads(self.wl("worklog", "--json")[1][0])["commits"]), 1)
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("c\n")
        self.git("add", "f")
        self.assertEqual(self.wl("fixup")[0], 0)
        self.assertEqual(self.wl("ready", "--no-gh", "--apply")[0], 0)
        final_tip = self.git("rev-parse", "HEAD")
        self.assertEqual(self.wl("close", "--no-gh", "--apply")[0], 0)
        self.assertEqual(self.git("rev-parse", "refs/heads/main", cwd=self.origin), final_tip)

    def test_unrelated_histories_with_stale_lease_and_detached_head(self):
        self.commit("f", "b\n", "Base [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "HEAD")
        other = self.clone_on("other-orph", "main")
        self.git("switch", "-q", "--orphan", "w", cwd=other)
        self.commit_in(other, "o", "o\n", "Unrelated [w]")
        self.git("push", "-q", "-f", "origin", "w", cwd=other)
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty keep\n")
        self.assertEqual(
            self.wl("rebase", "--apply", env={"BIN": "1"}),
            (1, ["w shares no history with origin/w"]),
        )
        with open(os.path.join(self.repo, "f")) as f:
            self.assertEqual(f.read(), "dirty keep\n")

        self.git("checkout", "f")
        self.git("switch", "-q", "--detach")
        for cmd in (("push",), ("pr",), ("ready", "--local"), ("sign", "--local"), ("close",)):
            with self.subTest(detached=cmd):
                self.assertEqual(self.wl(*cmd), (1, ["detached"]))


class NetworkLossRecovery(ConcurrencyCase):
    """Simulate total network/origin loss mid-command (right after fetch) and verify clean
    recovery once origin returns."""

    gh = GRAFT_GH

    def setUp(self):
        super().setUp()
        self.install_race_shim()
        self.offline = self.origin + ".offline"

    def drop_origin_env(self):
        marker = os.path.join(self.dir, "drop-done")
        if os.path.exists(marker):
            os.remove(marker)
        return {
            "WL_AFTER_FETCH": f'mv "{self.origin}" "{self.offline}"',
            "WL_AFTER_FETCH_DONE": marker,
        }

    def restore_origin(self):
        if os.path.exists(self.offline):
            os.rename(self.offline, self.origin)

    def test_push_recovers_from_losing_origin(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push", env=self.drop_origin_env()), (1, ["push failed"]))
        self.restore_origin()
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), tip)

    def test_ready_folded_before_losing_origin_is_pushed_after(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "fixup", f"--fixup={tip}")
        self.assertEqual(self.wl("push")[0], 0)
        code, out = self.wl("ready", "--no-gh", "--apply", env=self.drop_origin_env())
        self.assertEqual((code, out[-1]), (1, "push failed"))
        self.restore_origin()
        self.assertEqual(self.wl("push", "--apply"), (0, ["w pushed"]))
        self.assertEqual(self.git("show", "w:f", cwd=self.origin), "c")

    def test_close_recovers_from_losing_origin(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(
            self.wl("close", "--no-gh", "--apply", env=self.drop_origin_env()),
            (1, ["push failed"]),
        )
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.restore_origin()
        self.assertEqual(
            self.wl("close", "--no-gh", "--apply"), (0, ["w fast-forwarded", "w closed"])
        )
        self.assertEqual(self.git("rev-parse", "refs/heads/main", cwd=self.origin), tip)

    def test_prune_recovers_from_losing_origin(self):
        self.git("push", "-q", "origin", "main:leftover")
        self.git("switch", "-q", "main")
        code, _out = self.wl("prune", "--no-gh", "--apply", env=self.drop_origin_env())
        self.assertEqual(code, 1)
        self.restore_origin()
        self.assertEqual(self.wl("prune", "--no-gh", "--apply")[0], 0)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/leftover"), "")

    def test_graft_recovers_from_losing_origin(self):
        self.git("switch", "-q", "main")
        fork = self.clone_on("fork", "main")
        head = self.commit_in(fork, "g", "g\n", "Add g", "--no-gpg-sign")
        self.git("push", "-q", "origin", "HEAD:refs/pull/3/head", cwd=fork)
        with open(os.path.join(self.dir, "bin", "pr"), "w") as f:
            json.dump(
                {"state": "OPEN", "isDraft": False, "baseRefName": "main", "headRefOid": head},
                f,
            )
        code, _out = self.wl("graft", "3", "gx", "--apply", env=self.drop_origin_env())
        self.assertEqual(code, 1)
        self.restore_origin()
        self.assertEqual(self.wl("graft", "3", "gx", "--apply")[0], 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)


def _wait_file(path, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if os.path.exists(path):
            with open(path) as f:
                text = f.read().strip()
            if text:
                return text
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for {path}")


class Interrupts(ConcurrencyCase):
    """Ctrl-C, SIGINT to wl's process group, unwinds what wl started."""

    def interrupt(self, args, ready, env=None):
        """Run wl with args in its own process group, interrupt it once a child wrote ready."""
        p = subprocess.Popen(
            [WL, *args],
            cwd=self.repo,
            env={**self.env, **(env or {})},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        _wait_file(ready)
        os.killpg(p.pid, signal.SIGINT)
        out, err = p.communicate(timeout=10)
        self.assertEqual(p.returncode, 130, f"{out}\n{err}")
        self.assertNotIn("Traceback", err)

    def test_interrupted_rebase_is_aborted(self):
        orig = self.commit("f", "b\n", "Say b [w]")
        other = self.clone_on("other-main", "main")
        self.commit_in(other, "m", "m\n", "Main m")
        self.git("push", "-q", "origin", "main", cwd=other)
        self.git("fetch", "-q", "origin")
        ready = os.path.join(self.dir, "rebase-ready")
        # The rebase stops in its todo editor, as when git waits on a hook.
        seq = os.path.join(self.dir, "bin", "pause-seq")
        with open(seq, "w") as f:
            f.write(f'#!/bin/sh\necho "$$" > "{ready}"\nexec sleep 30\n')
        os.chmod(seq, 0o755)
        self.install_shim(f"""
if "rebase" in args and "--abort" not in args:
    os.environ["GIT_SEQUENCE_EDITOR"] = {seq!r}
    args.insert(args.index("rebase") + 1, "-i")
""")
        self.interrupt(("rebase", "--local", "--apply"), ready)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".git", "rebase-merge")))
        self.assertEqual(self.git("branch", "--show-current"), "w")
        self.assertEqual(self.git("rev-parse", "HEAD"), orig)

    def test_interrupted_ready_dry_run_leaves_no_worktree_or_tempfile(self):
        first = self.commit("f", "b\n", "Say b")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        ready = os.path.join(self.dir, "ready-pid")
        tmp_dir = os.path.join(self.dir, "tmp")
        os.makedirs(tmp_dir)
        self.install_shim(f"""
if "rebase" in args and "--abort" not in args:
    with open({ready!r}, "w") as out:
        out.write(str(os.getpid()))
    os.execv({SLEEP_BIN!r}, ["sleep", "30"])
""")
        self.interrupt(("ready", "--local"), ready, {"TMPDIR": tmp_dir})
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
        self.assertEqual(os.listdir(tmp_dir), [])


class SameCheckoutInterference(ConcurrencyCase):
    """Concurrent git commit or git switch in the same checkout during wl commands."""

    def _install_gh_hook(self, on_match, hook_cmd, base_script=None):
        gh = os.path.join(self.dir, "bin", "gh")
        done = os.path.join(self.dir, "gh-hook-done")
        if os.path.exists(done):
            os.remove(done)
        base = base_script or self.gh
        body = base.split("\n", 1)[1] if base.startswith("#!") else base
        with open(gh, "w") as f:
            f.write(
                f"#!/bin/sh\n"
                f'echo "$GH_REPO $*" >> "$(dirname "$0")/calls"\n'
                f'case "$*" in\n'
                f'  *"{on_match}"*) if [ ! -f "{done}" ]; then touch "{done}"; {hook_cmd}; fi ;;\n'
                f"esac\n"
                f"{body}"
            )
        os.chmod(gh, 0o755)

    def test_ready_refuses_if_branch_changed_locally_during_gh(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        hook = (
            f'echo extra > "{self.repo}/extra" && '
            f'"{REAL_GIT}" -C "{self.repo}" add extra && '
            f'"{REAL_GIT}" -C "{self.repo}" commit -q -m "Extra [w]"'
        )
        self._install_gh_hook("pr list", hook)
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (1, "w changed locally, run ready again"))
        self.assertEqual(self.git("log", "-1", "--format=%s"), "Extra [w]")

    def test_ready_no_gh_after_a_local_fold_pushes_it(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        self.assertEqual(self.wl("ready", "--local", "--apply")[1][-1], "w folded")
        self.assertEqual(self.wl("ready", "--no-gh", "--apply"), (0, ["w pushed"]))
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))

    def test_ready_individual_pins_tip_against_concurrent_commit_and_switch(self):
        self.commit("f", "b\n", "Say b [w]")
        second = self.commit("g", "g\n", "Say g [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")

        # 1) Concurrent git commit during CI step wait must not leak into origin/w or PR body.
        hook_commit = (
            f'echo wip > "{self.repo}/wip" && '
            f'"{REAL_GIT}" -C "{self.repo}" add wip && '
            f'"{REAL_GIT}" -C "{self.repo}" commit -q --no-gpg-sign -m "WIP unpushed [w]"'
        )
        step_real = os.path.join(self.dir, "bin", "step_gh_real")
        with open(step_real, "w") as f:
            f.write(STEP_GH)
        os.chmod(step_real, 0o755)
        self._install_gh_hook(
            "pr edit", hook_commit, base_script=f'#!/bin/sh\nexec "{step_real}" "$@"\n'
        )
        code, out = self.wl("ready", "--individual", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"), f"{out}\n{self.stderr}")
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), second)
        self.assertEqual(self.git("log", "-1", "--format=%s"), "WIP unpushed [w]")
        with open(os.path.join(self.dir, "bin", "body")) as f:
            body = f.read()
        self.assertEqual(body, "- Say b [w]\n- Say g [w]")

        # 2) Concurrent git switch main during CI step wait must not wipe the PR body.
        self.git("reset", "-q", "--hard", second)
        os.remove(os.path.join(self.dir, "bin", "checked"))
        os.remove(os.path.join(self.dir, "bin", "ready"))
        hook_switch = f'"{REAL_GIT}" -C "{self.repo}" switch -q main'
        self._install_gh_hook(
            "pr edit", hook_switch, base_script=f'#!/bin/sh\nexec "{step_real}" "$@"\n'
        )
        code, out = self.wl("ready", "--individual", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"), f"{out}\n{self.stderr}")
        with open(os.path.join(self.dir, "bin", "body")) as f:
            self.assertEqual(f.read(), "- Say b [w]\n- Say g [w]")

    def test_pr_pins_tip_against_concurrent_commit_and_switch(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        hook = (
            f'echo extra > "{self.repo}/extra" && '
            f'"{REAL_GIT}" -C "{self.repo}" add extra && '
            f'"{REAL_GIT}" -C "{self.repo}" commit -q -m "Unpushed extra [w]" && '
            f'"{REAL_GIT}" -C "{self.repo}" switch -q main'
        )
        self._install_gh_hook("pr view", hook)
        code, out = self.wl("pr", "--apply")
        self.assertEqual((code, out[-1]), (0, "#5 updated"))
        self.assertTrue(
            any(c.endswith(" pr edit 5 --body - Say b [w]") for c in self.calls()),
            self.calls(),
        )
        self.assertNotIn("Unpushed extra", "\n".join(self.calls()))
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), tip)

    def test_push_pins_head_and_sets_upstream_on_workline_despite_switch(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        # Pre-receive hook switches the checkout to main while git push is in flight.
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write(
                f"#!/bin/sh\n"
                f"unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR "
                f"GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_QUARANTINE_PATH\n"
                f'"{REAL_GIT}" -C "{self.repo}" switch -q main\n'
            )
        os.chmod(hook, 0o755)
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        self.assertEqual(self.git("rev-parse", "refs/heads/w", cwd=self.origin), tip)
        self.assertEqual(
            self.git("for-each-ref", "--format=%(upstream)", "refs/heads/w"),
            "refs/remotes/origin/w",
        )
        self.assertEqual(
            self.git("for-each-ref", "--format=%(upstream)", "refs/heads/main"),
            "refs/remotes/origin/main",
        )

    def test_close_keeps_a_branch_committed_to_during_gh(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([{"number": 5, "isCrossRepository": False}], f)
        hook_commit = (
            f'echo extra > "{self.repo}/extra" && '
            f'"{REAL_GIT}" -C "{self.repo}" add extra && '
            f'"{REAL_GIT}" -C "{self.repo}" commit -q -m "Extra [w]"'
        )
        self._install_gh_hook("pr list", hook_commit, base_script=LANDING_GH)
        self.assertEqual(
            self.wl("close", "--no-merge", "--apply"),
            (1, ["#5 closed", "w moved locally, kept"]),
        )
        self.assertEqual(self.git("log", "-1", "--format=%s", "refs/heads/w"), "Extra [w]")
        self.assertEqual(self.git("rev-parse", "refs/heads/w^"), tip)

    def test_close_keeps_a_branch_moved_during_origin_delete(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        late = self.git("commit-tree", "HEAD^{tree}", "-p", tip, "-m", "Late commit [w]")
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write(
                f"#!/bin/sh\n"
                f"unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE\n"
                f'"{REAL_GIT}" -C "{self.repo}" update-ref refs/heads/w {late}\n'
            )
        os.chmod(hook, 0o755)
        self.assertEqual(
            self.wl("close", "--no-merge", "--no-gh", "--apply"),
            (1, ["w moved locally, kept"]),
        )
        self.assertEqual(self.git("rev-parse", "refs/heads/w"), late)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/w"), "")

    def test_prune_keeps_local_branch_if_moved_during_origin_delete(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w", "w:main")
        self.git("switch", "-q", "main")
        extra = self.git("commit-tree", f"{tip}^{{tree}}", "-p", tip, "-m", "Late commit [w]")
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write(
                f"#!/bin/sh\n"
                f"unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE\n"
                f'"{REAL_GIT}" -C "{self.repo}" update-ref refs/heads/w {extra}\n'
            )
        os.chmod(hook, 0o755)
        self.assertEqual(
            self.wl("prune", "--no-gh", "--apply"),
            (1, [f"deleted origin/w at {tip[:7]}", "w moved locally, kept"]),
        )
        self.assertEqual(self.git("rev-parse", "refs/heads/w"), extra)

    def test_close_lands_the_tip_it_checked_and_keeps_a_concurrent_commit(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        pr = {
            "number": 5,
            "url": "https://github.com/o/r/pull/5",
            "headRefOid": tip,
            "isDraft": False,
            "reviewDecision": "",
            "reviews": [],
            "isCrossRepository": False,
            "statusCheckRollup": [check_run("test")],
            "updatedAt": "2026-01-01T00:00:00Z",
            "closingIssuesReferences": [
                {"number": 94, "repository": {"name": "r", "owner": {"login": "o"}}}
            ],
        }
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([pr], f)
        hook = (
            f'echo extra > "{self.repo}/extra" && '
            f'"{REAL_GIT}" -C "{self.repo}" add extra && '
            f'"{REAL_GIT}" -C "{self.repo}" commit -q -m "Extra [w]"'
        )
        self._install_gh_hook("--state open", hook, base_script=LANDING_GH)
        self.assertEqual(
            self.wl("close", "--apply"),
            (1, ["w fast-forwarded", "r#94 closed", "w moved locally, kept"]),
        )
        self.assertEqual(self.git("rev-parse", "refs/heads/main", cwd=self.origin), tip)
        self.assertEqual(self.git("rev-parse", "refs/heads/w^"), tip)


class ReadyRebaseHardening(ConcurrencyCase):
    """Edge cases in ready's interactive rebase: updateRefs, unpack failure, commentString."""

    def test_ready_dry_run_never_mutates_other_branches_under_update_refs(self):
        first = self.commit("f", "b\n", "Say b")
        self.git("branch", "checkpoint", first)
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        n = int(self.env["GIT_CONFIG_COUNT"])
        env = {
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "rebase.updateRefs",
            f"GIT_CONFIG_VALUE_{n}": "true",
        }
        code, out = self.wl("ready", "--local", env=env)
        self.assertEqual((code, out[-1]), (0, "w folded (dry-run)"))
        self.assertEqual(self.git("rev-parse", "refs/heads/checkpoint"), first)

    def test_consecutive_fixup_unpack_failure_after_emptied_fixup_never_drops_commit(self):
        self.commit("keep", "k\n", "Keep k [w]")
        c1 = self.commit("g", "1\n", "Add g [w]")
        self.git("rm", "-q", "g")
        self.git("commit", "-q", f"--fixup={c1}")
        self.commit("h", "h\n", "fixup", f"--fixup={c1}")
        self.git("rm", "-q", "h")
        self.git("commit", "-q", "-m", "Drop h [w]")
        tip = self.git("rev-parse", "HEAD")
        with open(os.path.join(self.repo, "h"), "w") as f:
            f.write("untracked precious\n")
        code, out = self.wl("ready", "--local", "--apply")
        self.assertEqual((code, out[-1]), (1, "w not rebased"))
        self.assertIn("untracked working tree files would be overwritten", self.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), tip)
        with open(os.path.join(self.repo, "h")) as f:
            self.assertEqual(f.read(), "untracked precious\n")

    def test_comment_string_and_auto_preserve_zero_window_empty_fold_and_squash_tag(self):
        # 1) Multi-char core.commentString=//: cancelling fixup aborts without moving branch.
        first = self.commit("f", "b\n", "Say b [w]")
        tip = self.commit("f", "a\n", "fixup", f"--fixup={first}")
        before = self.git("reflog", "show", "--format=%H", "refs/heads/w")
        n = int(self.env["GIT_CONFIG_COUNT"])
        cs_env = {
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "core.commentString",
            f"GIT_CONFIG_VALUE_{n}": "//",
        }
        code, out = self.wl("ready", "--local", "--apply", env=cs_env)
        self.assertEqual(
            (code, out[-1]), (1, "w empty after fold, close --no-merge to discard")
        )
        self.assertEqual(self.git("rev-parse", "refs/heads/w"), tip)
        self.assertEqual(self.git("reflog", "show", "--format=%H", "refs/heads/w"), before)

        # 2) core.commentString=// with squash! tags the commit subject, not the // comment.
        self.git("reset", "-q", "--hard", "origin/main")
        s1 = self.commit("f", "b\n", "Say b")
        self.commit("f", "c\n", "squash msg", f"--squash={s1}")
        code, out = self.wl("ready", "--local", "--apply", env=cs_env)
        self.assertEqual((code, out[-1]), (0, "w folded"), f"{out}\n{self.stderr}")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "Say b [w]")

        # 3) core.commentChar=auto with a #-prefixed subject still aborts zero-window.
        self.git("reset", "-q", "--hard", "origin/main")
        auto_env = {
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "core.commentChar",
            f"GIT_CONFIG_VALUE_{n}": "auto",
        }
        h1 = self.commit("f", "b\n", "#hash subject [w]")
        tip2 = self.commit("f", "a\n", "fixup", f"--fixup={h1}")
        before2 = self.git("reflog", "show", "--format=%H", "refs/heads/w")
        code, out = self.wl("ready", "--local", "--apply", env=auto_env)
        self.assertEqual(
            (code, out[-1]), (1, "w empty after fold, close --no-merge to discard")
        )
        self.assertEqual(self.git("rev-parse", "refs/heads/w"), tip2)
        self.assertEqual(self.git("reflog", "show", "--format=%H", "refs/heads/w"), before2)


if __name__ == "__main__":
    unittest.main()
