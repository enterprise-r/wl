"""Fault-injection tests: inject failure at every state-changing git step of wl commands."""

import json
import os
import shutil
import subprocess
import unittest

from tests.fixture import (
    LANDING_GH,
    STEP_GH,
    PullRequestCase,
    SandboxCase,
    check_run,
    review,
)
from tests.test_graft import GRAFT_GH

REAL_GIT = shutil.which("git")

# Real git wrapper that logs or fails a numbered state-changing git invocation.
GIT_SHIM = f"""#!{os.sys.executable}
import os, sys

REAL_GIT = {REAL_GIT!r}
STATE_CHANGING = {{
    "fetch",
    "push",
    "rebase",
    "merge",
    "switch",
    "checkout",
    "reset",
    "clean",
    "update-ref",
    "commit",
    "cherry-pick",
    "revert",
    "rm",
    "mv",
}}


def subcommand(argv):
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a, argv[i + 1 :]
    return "", []


def is_mutating(cmd, rest):
    if cmd in STATE_CHANGING:
        return True
    if cmd == "branch":
        return any(
            a in ("-D", "-d", "-f", "-m", "-M") or a.startswith("--set-upstream-to")
            for a in rest
        )
    if cmd == "worktree":
        return bool(rest) and rest[0] in ("add", "remove", "prune")
    return False


args = sys.argv[1:]
if os.environ.get("WL_IN_GIT"):
    os.execv(REAL_GIT, [REAL_GIT, *args])
cmd, rest = subcommand(args)
state_file = os.environ.get("WL_FAULT_STATE")
if state_file and is_mutating(cmd, rest):
    if os.path.exists(state_file):
        with open(state_file) as f:
            n = int(f.read().strip() or "0")
    else:
        n = 0
    with open(state_file, "w") as f:
        f.write(str(n + 1))
    log_file = os.environ.get("WL_FAULT_LOG")
    if log_file:
        with open(log_file, "a") as f:
            f.write(f"{{n}}: {{cmd}} {{' '.join(rest)}}\\n")
    fault_at = os.environ.get("WL_FAULT_AT")
    if fault_at is not None and fault_at != "" and n == int(fault_at):
        sys.stderr.write(f"fatal: injected fault at step {{n}} ({{cmd}})\\n")
        sys.exit(1)

os.environ["WL_IN_GIT"] = "1"
os.execv(REAL_GIT, [REAL_GIT, *args])
"""


def step_command(desc):
    """The git command of a step as discover_steps lists it: "<n>: <command> <args>"."""
    return desc.split()[1]


class FaultCase(SandboxCase):
    """Base for fault-injection tests using a real-git shim in bin/git."""

    def setUp(self):
        super().setUp()
        self._install_shim()

    def _install_shim(self):
        shim = os.path.join(self.dir, "bin", "git")
        with open(shim, "w") as f:
            f.write(GIT_SHIM)
        os.chmod(shim, 0o755)
        self.keep_file = os.path.join(self.repo, "keep-untracked.txt")
        with open(self.keep_file, "w") as f:
            f.write("precious untracked data\n")

    def real_git(self, *args, cwd=None, env=None):
        return subprocess.run(
            [REAL_GIT, *args],
            cwd=cwd or self.repo,
            env={**self.env, **(env or {})},
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def assert_clean_invariants(self, expected_commits=(), check_keep=True):
        """Assert no half-finished rebase, no lost untracked file, and every commit object
        remains present in the repository or origin."""
        gitdir = os.path.join(self.repo, ".git")
        self.assertFalse(os.path.exists(os.path.join(gitdir, "rebase-merge")))
        self.assertFalse(os.path.exists(os.path.join(gitdir, "rebase-apply")))
        if check_keep:
            self.assertTrue(os.path.exists(self.keep_file), "untracked file was lost")
            with open(self.keep_file) as f:
                self.assertEqual(f.read(), "precious untracked data\n")
        for sha in expected_commits:
            in_local = (
                subprocess.run(
                    [REAL_GIT, "cat-file", "-e", f"{sha}^{{commit}}"],
                    check=False,
                    cwd=self.repo,
                    env=self.env,
                    stderr=subprocess.DEVNULL,
                ).returncode
                == 0
            )
            in_origin = (
                subprocess.run(
                    [REAL_GIT, "cat-file", "-e", f"{sha}^{{commit}}"],
                    check=False,
                    cwd=self.origin,
                    env=self.env,
                    stderr=subprocess.DEVNULL,
                ).returncode
                == 0
            )
            self.assertTrue(in_local or in_origin, f"commit {sha} disappeared")

    def discover_steps(self, setup_fn, cmd_args, env=None):
        """Run setup_fn and cmd_args once cleanly, returning the list of state-changing git
        steps executed."""
        log = os.path.join(self.dir, "fault-log")
        state = os.path.join(self.dir, "fault-state")
        for p in (log, state):
            if os.path.exists(p):
                os.remove(p)
        setup_fn()
        code, out = self.wl(
            *cmd_args, env={**(env or {}), "WL_FAULT_STATE": state, "WL_FAULT_LOG": log}
        )
        self.assertEqual(code, 0, f"clean run failed: {out}\n{self.stderr}")
        with open(log) as f:
            steps = f.read().splitlines()
        self.assertTrue(steps, "expected at least one state-changing git step")
        return steps

    def fresh(self):
        """Clean up previous temp dir via unittest cleanup stack and initialize a fresh repo."""
        self.doCleanups()
        self.setUp()

    def assert_faulted(self, code, desc):
        """A fault fails the command, but for one at an update-ref: wl only notes those refs,
        as its lease, and goes on."""
        want = 0 if step_command(desc) == "update-ref" else 1
        self.assertEqual(code, want, f"exit {code} after a fault at {desc}")

    def run_fault(self, step, cmd_args, env=None):
        state = os.path.join(self.dir, "fault-state")
        if os.path.exists(state):
            os.remove(state)
        return self.wl(
            *cmd_args, env={**(env or {}), "WL_FAULT_STATE": state, "WL_FAULT_AT": str(step)}
        )


class ReadFaults(SandboxCase):
    """A git command wl cannot go on without ends it: exit 1, git's error and no output."""

    def assert_ends(self, words, *args):
        with self.subTest(words=words, args=args):
            self.assertEqual(self.wl(*args, env=self.failing_git(words)), (1, []))
            self.assertEqual(self.stderr, "fatal: injected\n")

    def test_an_inspection_git_fails_ends(self):
        self.commit("f", "b\n", "Say b [w]")
        for words, command in (
            ("diff --name-status", "files"),
            ("diff --stat", "ds"),
            ("diff --numstat", "ds --json"),
            ("log -z", "worklog --json"),
            ("log --reverse", "news --json"),
        ):
            self.assert_ends(words, *command.split())

    def test_patch_names_the_checkout_git_fails_in(self):
        for mode in ([], ["--json"]):
            env = self.failing_git("--no-color --no-ext-diff")
            self.assertEqual(self.wl("patch", "--prefix", "sub", *mode, env=env), (1, []))
            self.assertEqual(self.stderr, "fatal: injected\nsub: diff failed\n")

    def test_prune_deletes_nothing_when_git_cannot_tell_what_landed(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("switch", "-q", "main")
        for words in ("log -p", "patch-id"):
            self.assert_ends(words, "prune", "--local", "--apply")
            self.assertEqual(self.git("rev-parse", "w"), tip)

    def test_nothing_is_pushed_when_git_cannot_list_what_the_commits_need(self):
        self.commit("f", "b\n", "Say b [w]", "--no-gpg-sign")
        for words, command in (
            ("rev-list --count", "push"),
            ("--format=%H %G?", "push"),
            ("rev-list --merges", "ready --no-gh --apply"),
            ("--format=fold %h %s", "ready --no-gh --apply"),
            ("--format=pick %h %s", "ready --no-gh --apply"),
            ("--no-walk=unsorted", "ready --no-gh --apply"),
        ):
            self.assert_ends(words, *command.split())
        self.assertEqual(self.git("ls-remote", "origin", "w"), "")

    def test_lease_refusal_ends_when_git_cannot_describe_what_origin_has(self):
        remote = self.commit("f", "b\n", "Origin b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("reset", "-q", "--hard", "HEAD^")
        self.commit("g", "g\n", "Local g [w]")
        for words in ("--format=origin %h %s", "rev-parse --short"):
            self.assert_ends(words, "push")
        self.assertEqual(self.git("rev-parse", "origin/w"), remote)

    def test_up_moved_before_git_fails_to_list_what_came_can_be_undone(self):
        was = self.git("rev-parse", "w")
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        for mode in ([], ["--json"]):
            self.git("reset", "-q", "--hard", was)
            self.assert_ends("log --reverse", "up", *mode)
            self.assertEqual(self.git("rev-parse", "w"), tip)
            self.assertEqual(self.wl("undo", "--apply")[0], 0)
            self.assertEqual(self.git("rev-parse", "w"), was)


class ReviewFaults(PullRequestCase):
    """checks, pr and ready say nothing when git cannot read or compare commits."""

    def test_checks_ends_when_git_cannot_compare_the_tip_with_the_review(self):
        old = self.tip
        self.tip = self.commit("f", "c\n", "Say c [w]")
        self.git("push", "-q", "origin", "w")
        self.prs(check_run("test"), reviews=[review("m", "APPROVED", old)])
        for words in ("--no-color --no-ext-diff", "patch-id"):
            with self.subTest(words):
                self.assertEqual(self.wl("checks", env=self.failing_git(words)), (1, []))
                self.assertEqual(self.stderr, "fatal: injected\n")

    def test_pr_and_ready_end_when_git_cannot_list_commits_for_the_body(self):
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            f.write("[]")
        env = self.failing_git("--format=%H %s")
        for command in (("pr", "--apply"), ("ready", "--apply")):
            with self.subTest(command):
                self.assertEqual(self.wl(*command, env=env), (1, []))
                self.assertEqual(self.stderr, "fatal: injected\n")
                self.assertFalse(any("create" in c or "edit" in c for c in self.calls()))


class RebaseFaults(FaultCase):
    """Inject failure at every state-changing git step of rebase (onto origin/w + origin/main)."""

    def setup_diverged_rebase(self):
        self.commit("f", "b\n", "Say b [w]")
        self.real_git("push", "-q", "-u", "origin", "w")
        self.real_git("update-ref", "refs/wl/lease/w", "origin/w")
        other = self.other()
        with open(os.path.join(other, "g"), "w") as f:
            f.write("g\n")
        self.real_git("add", "g", cwd=other)
        self.real_git("commit", "-q", "-m", "Origin g [w]", cwd=other)
        self.origin_g = self.real_git("rev-parse", "HEAD", cwd=other)
        self.real_git("push", "-q", "origin", "w", cwd=other)
        self.local_h = self.commit("h", "h\n", "Local h [w]")
        main_other = self.other("main")
        with open(os.path.join(main_other, "m"), "w") as f:
            f.write("m\n")
        self.real_git("add", "m", cwd=main_other)
        self.real_git("commit", "-q", "-m", "Main m", cwd=main_other)
        self.main_m = self.real_git("rev-parse", "HEAD", cwd=main_other)
        self.real_git("push", "-q", "origin", "main", cwd=main_other)

    def test_every_step_of_rebase_recovers_cleanly(self):
        steps = self.discover_steps(self.setup_diverged_rebase, ("rebase", "--apply"))
        for i, desc in enumerate(steps):
            with self.subTest(step=i, desc=desc):
                self.fresh()
                self.setup_diverged_rebase()
                code, _out = self.run_fault(i, ("rebase", "--apply"))
                self.assert_faulted(code, desc)
                self.assert_clean_invariants([self.origin_g, self.local_h, self.main_m])
                rc, out = self.wl("rebase", "--apply")
                self.assertEqual(rc, 0, f"recovery failed after step {i} ({desc}): {out}")
                self.assertEqual(
                    self.real_git(
                        "log", "--reverse", "--format=%s", "origin/main..HEAD"
                    ).splitlines(),
                    ["Say b [w]", "Origin g [w]", "Local h [w]"],
                )
                self.assertEqual(self.real_git("rev-parse", "origin/main"), self.main_m)
                self.assert_clean_invariants()


class ReadyFaults(FaultCase):
    """Inject failure at every state-changing git step of ready (fold + tag + push)."""

    def setup_ready(self):
        first = self.commit("f", "b\n", "Say b [#3]")
        self.commit("g", "g\n", "Add g")
        self.tip = self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.real_git("push", "-q", "-u", "origin", "w")
        self.real_git("update-ref", "refs/wl/lease/w", "origin/w")

    def test_every_step_of_ready_recovers_cleanly(self):
        steps = self.discover_steps(self.setup_ready, ("ready", "--apply"))
        for i, desc in enumerate(steps):
            with self.subTest(step=i, desc=desc):
                self.fresh()
                self.setup_ready()
                code, _out = self.run_fault(i, ("ready", "--apply"))
                self.assert_faulted(code, desc)
                self.assert_clean_invariants([self.tip])
                rc, out = self.wl("ready", "--apply")
                self.assertEqual(rc, 0, f"ready recovery failed at {i} ({desc}): {out}")
                self.assertEqual(
                    self.real_git(
                        "log", "--reverse", "--format=%s %G?", "origin/main..origin/w"
                    ).splitlines(),
                    ["Say b [w #3] G", "Add g [w] G"],
                )
                self.assertEqual(self.real_git("show", "origin/w:f"), "c")
                self.assert_clean_invariants()

    def test_a_fault_dropping_a_cancelled_commit_aborts_the_fold(self):
        self.commit("keep", "k\n", "Keep k [w]")
        first = self.commit("f", "b\n", "Say b [w]")
        tip = self.commit("f", "a\n", "fixup", f"--fixup={first}")
        # Step 0: rebase -i --autosquash; step 1: reset --quiet HEAD^ of the emptied commit.
        code, out = self.run_fault(1, ("ready", "--local", "--apply"))
        self.assertEqual((code, out[-1]), (1, "w not rebased"))
        self.assertEqual(self.real_git("rev-parse", "refs/heads/w"), tip)
        self.assert_clean_invariants()


class ReadyIndividualFaults(FaultCase):
    """Inject failure at every state-changing git step of ready --individual, starting from a
    ready PR to verify it is never left out of draft while short of HEAD."""

    gh = STEP_GH

    def setup_individual(self):
        first = self.commit("f", "b\n", "Say b")
        self.commit("g", "g\n", "Add g [w]")
        self.tip = self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.real_git("push", "-q", "origin", "w:refs/heads/w")
        self.real_git("update-ref", "refs/wl/lease/w", "origin/w")
        with open(os.path.join(self.dir, "bin", "checked"), "w") as f:
            f.write(self.tip + "\n")

    def test_every_step_of_ready_individual_preserves_ready_invariant_and_recovers(self):
        steps = self.discover_steps(
            self.setup_individual, ("ready", "--individual", "--apply")
        )
        for i, desc in enumerate(steps):
            with self.subTest(step=i, desc=desc):
                self.fresh()
                self.setup_individual()
                code, _out = self.run_fault(i, ("ready", "--individual", "--apply"))
                self.assert_faulted(code, desc)
                self.assert_clean_invariants([self.tip])
                origin_w = self.real_git("rev-parse", "refs/heads/w", cwd=self.origin)
                head = self.real_git("rev-parse", "HEAD")
                is_ready = os.path.exists(os.path.join(self.dir, "bin", "ready"))
                strict_ancestor = (
                    origin_w != head
                    and subprocess.run(
                        [REAL_GIT, "merge-base", "--is-ancestor", origin_w, head],
                        check=False,
                        cwd=self.repo,
                        env=self.env,
                    ).returncode
                    == 0
                )
                if strict_ancestor:
                    self.assertTrue(
                        is_ready, f"PR still a draft while stepping at step {i} ({desc})"
                    )
                rc, out = self.wl("ready", "--individual", "--apply")
                self.assertEqual(rc, 0, f"recovery failed at {i} ({desc}): {out}")
                self.assertEqual(
                    self.real_git("rev-parse", "refs/heads/w", cwd=self.origin),
                    self.real_git("rev-parse", "HEAD"),
                )
                self.assertEqual(
                    self.real_git(
                        "log", "--reverse", "--format=%s", "origin/main..origin/w"
                    ).splitlines(),
                    ["Say b [w]", "Add g [w]"],
                )
                self.assertTrue(os.path.exists(os.path.join(self.dir, "bin", "ready")))
                self.assert_clean_invariants()


class CloseFaults(FaultCase):
    """Inject failure at every state-changing git step of close (landing, landed, discard)."""

    gh = LANDING_GH

    def setup_close(self):
        self.tip = self.commit("f", "b\n", "Say b [w]")
        self.real_git("push", "-q", "-u", "origin", "w")
        pr = {
            "number": 5,
            "url": "https://github.com/o/r/pull/5",
            "headRefOid": self.tip,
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

    def setup_already_landed(self):
        self.setup_close()
        self.real_git("push", "-q", "origin", "w:main")

    def every_close_step(self, setup, args):
        """Fault each step of close with args from setup, in a sandbox of its own. Yields the
        step and whether close had switched to main by then, once it said why it failed."""
        steps = self.discover_steps(setup, args)
        switch = next(i for i, desc in enumerate(steps) if step_command(desc) == "switch")
        for i, desc in enumerate(steps):
            with self.subTest(step=i, desc=desc):
                self.fresh()
                setup()
                code, _out = self.run_fault(i, args)
                self.assert_faulted(code, desc)
                self.assert_clean_invariants([self.tip])
                switched = i > switch
                self.assertEqual(
                    self.real_git("branch", "--show-current"), "main" if switched else "w"
                )
                yield i, code == 1, switched
                self.assertEqual(self.real_git("branch", "--show-current"), "main")
                self.assertEqual(self.real_git("branch", "--list", "w"), "")
                self.assertEqual(self.real_git("ls-remote", "origin", "refs/heads/w"), "")
                self.assert_clean_invariants()

    def recover_landed(self, failed, switched, args):
        """Run close again where it failed on w; once on main, up and prune finish it."""
        if failed and not switched:
            self.assertEqual(self.wl(*args)[0], 0)
        elif failed:
            self.assertEqual(self.wl("up")[0], 0)
            self.assertEqual(self.wl("prune", "--no-gh", "--apply")[0], 0)
        self.assertEqual(self.real_git("rev-parse", "main"), self.tip)
        self.assertIn("issue close 94 --repo o/r --reason completed", self.calls())

    def test_every_step_of_close_apply_preserves_work_and_recovers(self):
        args = ("close", "--apply")
        for i, failed, switched in self.every_close_step(self.setup_close, args):
            # Once origin/main has landed, the linked issue is closed before a local fault.
            if self.real_git("rev-parse", "refs/heads/main", cwd=self.origin) == self.tip:
                self.assertIn("issue close 94 --repo o/r --reason completed", self.calls())
            self.recover_landed(failed, switched, args)
            self.assertEqual(
                self.real_git("rev-parse", "refs/heads/main", cwd=self.origin), self.tip
            )

    def test_every_step_of_already_landed_close_recovers(self):
        args = ("close",)
        for _i, failed, switched in self.every_close_step(self.setup_already_landed, args):
            self.recover_landed(failed, switched, args)

    def test_every_step_of_close_no_merge_recovers(self):
        args = ("close", "--no-merge", "--apply")
        for _i, failed, switched in self.every_close_step(self.setup_close, args):
            if failed and switched:  # back on w, to discard what is left of it
                self.assertEqual(self.wl("branch", "w")[0], 0)
            if failed:
                self.assertEqual(self.wl(*args)[0], 0)
            self.assertNotEqual(
                self.real_git("rev-parse", "refs/heads/main", cwd=self.origin), self.tip
            )


class UpFaults(FaultCase):
    """Inject failure at every state-changing git step of up (ff, reset, join, leave)."""

    def _run_up_case(self, setup_fn, args, want_branch, dirty_edit=False):
        steps = self.discover_steps(setup_fn, args)
        for i, desc in enumerate(steps):
            with self.subTest(step=i, desc=desc):
                self.fresh()
                setup_fn()
                code, _out = self.run_fault(i, args)
                self.assert_faulted(code, desc)
                self.assert_clean_invariants([self.target])
                if dirty_edit:
                    with open(os.path.join(self.repo, "f")) as f:
                        self.assertEqual(f.read(), "carried edit\n")
                rc, out = self.wl(*args)
                self.assertEqual(rc, 0, f"recovery failed at {i} ({desc}): {out}")
                self.assertEqual(self.real_git("branch", "--show-current"), want_branch)
                self.assertEqual(self.real_git("rev-parse", "HEAD"), self.target)
                if dirty_edit:
                    with open(os.path.join(self.repo, "f")) as f:
                        self.assertEqual(f.read(), "carried edit\n")
                self.assert_clean_invariants()

    def setup_ff(self):
        self.real_git("push", "-q", "-u", "origin", "w")
        other = self.other()
        with open(os.path.join(other, "g"), "w") as f:
            f.write("g\n")
        self.real_git("add", "g", cwd=other)
        self.real_git("commit", "-q", "-m", "Add g [w]", cwd=other)
        self.target = self.real_git("rev-parse", "HEAD", cwd=other)
        self.real_git("push", "-q", "origin", "w", cwd=other)

    def setup_diverged(self):
        self.setup_ff()
        self.commit("h", "h\n", "Local h [w]")

    def setup_join_behind(self):
        self.real_git("push", "-q", "origin", "main:v")
        self.real_git("branch", "-q", "v", "main")
        other = self.other("v")
        with open(os.path.join(other, "g"), "w") as f:
            f.write("g\n")
        self.real_git("add", "g", cwd=other)
        self.real_git("commit", "-q", "-m", "Add g [v]", cwd=other)
        self.target = self.real_git("rev-parse", "HEAD", cwd=other)
        self.real_git("push", "-q", "origin", "v", cwd=other)
        self.real_git("switch", "-q", "main")

    def setup_leave_carrying_edit(self):
        self.target = self.commit("f", "b\n", "Say b [w]")
        self.real_git("push", "-q", "-u", "origin", "w", "w:main")
        self.real_git("push", "-q", "origin", "--delete", "w")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("carried edit\n")

    def test_every_step_of_up_fast_forward(self):
        self._run_up_case(self.setup_ff, ("up",), "w")

    def test_every_step_of_up_diverged_reset(self):
        self._run_up_case(self.setup_diverged, ("up", "--apply"), "w")

    def test_every_step_of_up_join_behind(self):
        self._run_up_case(self.setup_join_behind, ("up", "v"), "v")

    def test_every_step_of_up_leave_preserves_carried_edits(self):
        self._run_up_case(self.setup_leave_carrying_edit, ("up",), "main", dirty_edit=True)


class SignFaults(FaultCase):
    """Inject failure at every state-changing git step of sign."""

    def setup_sign(self):
        self.tip = self.commit("f", "b\n", "Unsigned [w]", "--no-gpg-sign")
        self.real_git("push", "-q", "-u", "origin", "w")

    def test_every_step_of_sign_recovers_cleanly(self):
        steps = self.discover_steps(self.setup_sign, ("sign", "--apply"))
        for i, desc in enumerate(steps):
            with self.subTest(step=i, desc=desc):
                self.fresh()
                self.setup_sign()
                code, _out = self.run_fault(i, ("sign", "--apply"))
                self.assert_faulted(code, desc)
                self.assert_clean_invariants([self.tip])
                rc, out = self.wl("sign", "--apply")
                self.assertEqual(rc, 0, f"sign recovery failed at {i} ({desc}): {out}")
                self.assertEqual(
                    self.real_git("log", "--format=%G?", "origin/main..HEAD"), "G"
                )
                self.assert_clean_invariants()


class ResetFaults(FaultCase):
    """Inject failure at every state-changing git step of reset."""

    def setup_reset(self):
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")

    def test_every_step_of_reset_recovers_cleanly(self):
        steps = self.discover_steps(self.setup_reset, ("reset", "--apply"))
        for i, desc in enumerate(steps):
            with self.subTest(step=i, desc=desc):
                self.fresh()
                self.setup_reset()
                code, out = self.run_fault(i, ("reset", "--apply"))
                self.assert_faulted(code, desc)
                self.assert_clean_invariants(check_keep=False)
                rc, out = self.wl("reset", "--apply")
                self.assertEqual(rc, 0, f"reset recovery failed at {i} ({desc}): {out}")
                self.assertEqual(self.real_git("status", "--porcelain"), "")


class UndoFaults(FaultCase):
    """Inject failure at every state-changing git step of undo, after ready and a first push.
    Each fault leaves a slot whose undo goes on to what undo was to leave, or back from it."""

    def setup_ready(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("g", "g\n", "fixup", f"--fixup={first}")
        self.real_git("push", "-q", "-u", "origin", "w")
        self.real_git("update-ref", "refs/wl/lease/w", "origin/w")
        self.before = self.refs()
        self.assertEqual(self.wl("ready", "--no-gh", "--apply")[1][-1], "w pushed")
        self.after = self.refs()

    def setup_first_push(self):
        self.commit("f", "b\n", "Say b [w]")
        self.before = self.refs()
        self.assertEqual(self.wl("push")[1][-1], "w pushed")
        self.after = self.refs()

    def refs(self):
        origin = self.real_git(
            "for-each-ref", "--format=%(objectname)", "refs/heads/w", cwd=self.origin
        )
        lease = self.real_git("for-each-ref", "--format=%(objectname)", "refs/wl/lease/w")
        return self.real_git("rev-parse", "w"), origin, lease

    def _run_undo_case(self, setup):
        steps = self.discover_steps(setup, ("undo", "--apply"))
        for i, desc in enumerate(steps):
            with self.subTest(step=i, desc=desc):
                self.fresh()
                setup()
                code, out = self.run_fault(i, ("undo", "--apply"))
                # Undo goes on past its slot and the remote-tracking ref, which it only notes.
                noted = ("refs/wl/undo/", "refs/remotes/")
                self.assertEqual(code, 0 if any(ref in desc for ref in noted) else 1, desc)
                self.assert_clean_invariants([self.before[0], self.after[0]])
                for _ in range(2):
                    if self.refs() == self.before:
                        break
                    rc, out = self.wl("undo", "--apply")
                    self.assertEqual(rc, 0, f"undo recovery failed at {i} ({desc}): {out}")
                self.assertEqual(self.refs(), self.before)
                self.assert_clean_invariants()

    def test_every_step_of_undo_after_ready_recovers(self):
        self._run_undo_case(self.setup_ready)

    def test_every_step_of_undo_after_a_first_push_recovers(self):
        self._run_undo_case(self.setup_first_push)


class GraftFaults(FaultCase):
    """Inject failure at every state-changing git step of graft."""

    gh = GRAFT_GH

    def setup_graft(self):
        fork = self.other("main")
        with open(os.path.join(fork, "g"), "w") as f:
            f.write("g\n")
        self.real_git("add", "g", cwd=fork)
        self.real_git("-c", "commit.gpgsign=false", "commit", "-qm", "Add g", cwd=fork)
        self.real_git("push", "-q", "origin", "HEAD:refs/pull/3/head", cwd=fork)
        self.head = self.real_git("rev-parse", "HEAD", cwd=fork)
        pr = {
            "state": "OPEN",
            "isDraft": False,
            "baseRefName": "main",
            "headRefOid": self.head,
        }
        with open(os.path.join(self.dir, "bin", "pr"), "w") as f:
            json.dump(pr, f)
        self.real_git("switch", "-q", "main")
        self.real_git("branch", "-q", "-D", "w")

    def test_every_step_of_graft_preserves_state_and_recovers(self):
        steps = self.discover_steps(self.setup_graft, ("graft", "3", "x", "--apply"))
        for i, desc in enumerate(steps):
            with self.subTest(step=i, desc=desc):
                self.fresh()
                self.setup_graft()
                code, _out = self.run_fault(i, ("graft", "3", "x", "--apply"))
                self.assert_faulted(code, desc)
                self.assert_clean_invariants([self.head])
                remote_x = self.real_git("ls-remote", "origin", "refs/heads/x")
                if not remote_x:
                    rc, out = self.wl("graft", "3", "x", "--apply")
                elif remote_x.split()[0] == self.head:
                    if self.real_git("branch", "--show-current") != "x":
                        rc, out = self.wl("branch", "x")
                    else:
                        rc, out = 0, []
                else:
                    self.real_git("push", "-q", "origin", "--delete", "x")
                    rc, out = self.wl("graft", "3", "x", "--apply")
                self.assertEqual(rc, 0, f"graft recovery failed at {i} ({desc}): {out}")
                self.assertEqual(self.real_git("branch", "--show-current"), "x")
                self.assertEqual(self.real_git("rev-parse", "HEAD"), self.head)
                self.assertEqual(
                    self.real_git("rev-parse", "refs/heads/x", cwd=self.origin), self.head
                )
                self.assert_clean_invariants()


if __name__ == "__main__":
    unittest.main()
