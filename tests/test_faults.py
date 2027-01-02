"""Fault-injection tests: a git that fails at any call of wl, and what each command leaves."""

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

# Real git wrapper that numbers each call of wl, its arguments in $CALLS/<n>, and fails call
# $FAULT_AT as git does when it cannot answer. A call of git's own, or of the stub gh, which
# starts with --git-dir, is not one of wl.
GIT_SHIM = f"""#!/bin/sh
if [ -z "$WL_IN_GIT" ] && [ -n "$CALLS" ] && [ "$1" != --git-dir ]; then
  export WL_IN_GIT=1
  n=$(ls "$CALLS" | wc -l)
  echo "$*" >"$CALLS/$n"
  [ "$n" != "$FAULT_AT" ] || {{ echo "fatal: injected" >&2; exit 128; }}
fi
exec {REAL_GIT} "$@"
"""

# The calls wl goes on without, and exits 0: those that save the lease and the undo slot, which
# it says, and those that drop a ref once its branch is gone.
FORGIVEN = (
    "update-ref refs/wl/lease/",
    "update-ref refs/wl/undo/",
    "hash-object",
    "commit-tree",
    "update-ref -d",
)


class FaultCase(SandboxCase):
    """Base for the tests that walk the git calls of a command, failing each."""

    def setUp(self):
        super().setUp()
        self.keep_file = os.path.join(self.repo, "keep-untracked.txt")
        with open(self.keep_file, "w") as f:
            f.write("precious untracked data\n")

    def real_git(self, *args, cwd=None):
        return subprocess.run(
            [REAL_GIT, *args],
            cwd=cwd or self.repo,
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def fresh(self):
        """Start over in a new sandbox."""
        self.doCleanups()
        self.setUp()

    def walk(
        self,
        setup,
        *args,
        forgiven=FORGIVEN,
        quiet=(),
        apart=(),
        check=None,
        again=None,
        part=slice(None),
    ):
        """Fail each git call of wl args in turn, each from a copy of what setup leaves.

        - A call with one of forgiven in it exits 0 and leaves the branches a clean run does.
        - Any other exits 1 with git's error, but one of quiet, and once origin moved, says what
          was done. check() then looks at what is left.
        - again(), or the same command, then ends where a clean run does.
        - None ends in a traceback, loses the untracked file, or leaves a rebase open, but when
          it is the abort that fails: the next command says so.

        Another test has those with one of apart fail. part is the calls to fail, for a long walk
        to be several tests, which run at once."""
        setup()
        shim = os.path.join(self.dir, "bin", "git")
        with open(shim, "w") as f:
            f.write(GIT_SHIM)
        os.chmod(shim, 0o755)
        calls = os.path.join(self.dir, "git-calls")
        os.mkdir(calls)
        saved = self.dir + ".saved"
        self.addCleanup(shutil.rmtree, saved)
        shutil.copytree(self.dir, saved, symlinks=True)
        origin, start = self.branches(self.origin), self.checkout()
        # One date, for wl to make the same commits each time.
        date = "2026-01-01T00:00:00Z"
        self.env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        clean = self.wl(*args, env={"CALLS": calls})
        end, kept = self.ends(), os.path.exists(self.keep_file)
        made = {}
        for name in sorted(os.listdir(calls), key=int)[part]:
            with open(os.path.join(calls, name)) as f:
                made[name] = f.read().strip()

        def has(call, words):
            return any(w in call for w in words)

        for name, call in made.items():
            if has(call, apart):
                continue
            shutil.rmtree(self.dir)
            shutil.copytree(saved, self.dir, symlinks=True)
            code, out = self.wl(*args, env={"CALLS": calls, "FAULT_AT": name})
            with self.subTest(args=args, call=call):
                self.assertNotIn("Traceback", self.stderr)
                self.assertTrue(os.path.exists(self.keep_file) or not kept)
                if has(call, forgiven):
                    self.assertEqual((code, self.ends()), (clean[0], end))
                    continue
                self.assertEqual(code, 1)
                if not has(call, quiet):
                    self.assertIn("injected", "\n".join([self.stderr, *out]))
                if self.branches(self.origin) != origin:
                    said = [line for line in out if not line.startswith("warning: ")]
                    self.assertTrue(said, "origin moved, and nothing says so")
                if check:
                    check()
                is_open = os.path.exists(os.path.join(self.repo, ".git", "rebase-merge"))
                self.assertEqual(is_open, "rebase --abort" in call)
                if is_open:
                    refusal = "rebase in progress, finish or abort it"
                    self.assertEqual(self.wl(*args), (1, [refusal]))
                    self.real_git("rebase", "--abort")
                # From where it started, the same command is the clean run.
                if self.checkout() != start and self.ends() != end:
                    if again:
                        again()
                    else:
                        self.assertEqual(self.wl(*args)[0], clean[0])
                    self.assertEqual(self.ends(), end)

    def ends(self):
        """Where a command ends: the branches here and on origin."""
        return self.branches(self.repo), self.branches(self.origin)

    def branches(self, repo):
        """HEAD and the branches of repo, those of its origin included."""
        pattern = ("--format=%(refname) %(objectname)", "refs/heads", "refs/remotes")
        with open(os.path.join(repo, "HEAD" if repo == self.origin else ".git/HEAD")) as f:
            return f.read(), self.real_git("for-each-ref", *pattern, cwd=repo)

    def checkout(self):
        """All a command may move in the checkout: refs, config and uncommitted changes."""
        with open(os.path.join(self.repo, ".git", "config")) as f:
            config = f.read()
        with open(os.path.join(self.repo, ".git", "HEAD")) as f:
            head = f.read()
        return head, config, self.real_git("for-each-ref"), self.real_git("status", "-s")

    def current(self):
        return self.real_git("branch", "--show-current")

    def commit_on(self, branch, name, message):
        """Commit a file name on branch of a second clone and push it. Returns its SHA."""
        other = self.other(branch)
        with open(os.path.join(other, name), "w") as f:
            f.write(f"{name}\n")
        self.real_git("add", name, cwd=other)
        self.real_git("commit", "-q", "-m", message, cwd=other)
        self.real_git("push", "-q", "origin", branch, cwd=other)
        return self.real_git("rev-parse", "HEAD", cwd=other)


class ReadFaults(SandboxCase):
    """A git command wl cannot go on without ends it: exit 1, git's error and no output."""

    def assert_ends(self, words, *args):
        with self.subTest(words=words, args=args):
            self.assertEqual(self.wl(*args, env=self.failing_git(words)), (1, []))
            self.assertEqual(self.stderr, "fatal: injected\n")

    def test_a_checkout_with_no_origin_says_so(self):
        self.git("remote", "remove", "origin")
        self.assertEqual(self.wl("checks"), (1, ["no origin URL"]))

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
    """pr and ready propose nothing when git cannot read the commits."""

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
    """rebase, onto origin/w then origin/main."""

    def setup_diverged(self):
        self.commit("f", "b\n", "Say b [w]")
        self.real_git("push", "-q", "-u", "origin", "w")
        self.real_git("update-ref", "refs/wl/lease/w", "origin/w")
        self.commit_on("w", "g", "Origin g [w]")
        self.commit("h", "h\n", "Local h [w]")
        self.commit_on("main", "m", "Main m")

    def setup_conflicting(self):
        self.setup_diverged()
        self.commit("g", "mine\n", "Local g [w]")

    def test_rebase(self):
        self.walk(self.setup_diverged, "rebase", "--apply")

    def test_rebase_onto_branch(self):
        self.walk(self.setup_diverged, "rebase", "--onto", "branch", "--apply")

    def test_a_rebase_that_conflicts(self):
        self.walk(self.setup_conflicting, "rebase", "--apply", quiet=("rebase --abort",))


class ReadyFaults(FaultCase):
    """ready, which folds, tags, signs and pushes."""

    def setup_ready(self):
        first = self.commit("f", "b\n", "Say b [#3]")
        self.commit("g", "g\n", "Add g", "--no-gpg-sign")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.real_git("push", "-q", "-u", "origin", "w")
        self.real_git("update-ref", "refs/wl/lease/w", "origin/w")

    def setup_conflicting(self):
        self.setup_ready()
        first = self.real_git("rev-parse", "HEAD~2")
        self.commit("g", "g2\n", "fixup", f"--fixup={first}")

    def setup_cancelled(self):
        self.commit("keep", "k\n", "Keep k [w]")
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "a\n", "fixup", f"--fixup={first}")

    def test_ready(self):
        self.walk(self.setup_ready, "ready", "--apply")

    def test_a_dry_run_of_ready(self):
        # The fold it tries keeps git's error to itself, and nothing needs its worktree gone.
        forgiven = (*FORGIVEN, "worktree remove")
        self.walk(self.setup_ready, "ready", forgiven=forgiven, quiet=("--autosquash",))

    def test_a_fold_that_conflicts(self):
        args = ("ready", "--local", "--apply")
        self.walk(self.setup_conflicting, *args, quiet=("rebase --abort",))

    def test_a_fold_that_cancels_a_commit(self):
        self.walk(self.setup_cancelled, "ready", "--local", "--apply")


class ReadyIndividualFaults(FaultCase):
    """ready --individual, from a draft: never left one while origin is short of HEAD."""

    gh = STEP_GH

    def setup_individual(self):
        first = self.commit("f", "b\n", "Say b")
        self.commit("g", "g\n", "Add g [w]")
        tip = self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.real_git("push", "-q", "origin", "w:refs/heads/w")
        self.real_git("update-ref", "refs/wl/lease/w", "origin/w")
        with open(os.path.join(self.dir, "bin", "checked"), "w") as f:
            f.write(tip + "\n")

    def is_ready(self):
        return os.path.exists(os.path.join(self.dir, "bin", "ready"))

    def check_stepping(self):
        """Once origin/w is at a commit under HEAD, the pull request is out of draft."""
        at = self.real_git("rev-parse", "refs/heads/w", cwd=self.origin)
        if at in self.real_git("rev-list", "HEAD^").splitlines():
            self.assertTrue(self.is_ready())

    def finish(self):
        self.assertEqual(self.wl("ready", "--individual", "--apply")[0], 0)
        self.assertTrue(self.is_ready())

    def walk_third(self, first):
        args = ("ready", "--individual", "--apply")
        check, again, part = self.check_stepping, self.finish, slice(first, None, 3)
        self.walk(self.setup_individual, *args, check=check, again=again, part=part)

    def test_ready_individual(self):
        self.walk_third(0)

    def test_ready_individual_second_third(self):
        self.walk_third(1)

    def test_ready_individual_last_third(self):
        self.walk_third(2)


class PullRequestFaults(FaultCase):
    """pr, checks and close: landing, landed and discarding."""

    gh = LANDING_GH

    def setup_proposed(self):
        self.tip = self.commit("f", "b\n", "Say b [w]")
        self.real_git("push", "-q", "-u", "origin", "w")
        self.prs(self.tip)

    def setup_approved(self):
        """A pull request approved before its commit was reworded."""
        self.setup_proposed()
        approved = self.tip
        self.real_git("commit", "-q", "--amend", "-m", "Say c [w]")
        self.real_git("push", "-q", "--force", "origin", "w")
        self.tip = self.real_git("rev-parse", "HEAD")
        self.prs(self.tip, review("m", "APPROVED", approved))

    def setup_landed(self):
        self.setup_proposed()
        self.real_git("push", "-q", "origin", "w:main")

    def prs(self, head, *reviews):
        pr = {
            "number": 5,
            "url": "https://github.com/o/r/pull/5",
            "headRefOid": head,
            "isDraft": False,
            "reviewDecision": "",
            "reviews": reviews,
            "isCrossRepository": False,
            "statusCheckRollup": [check_run("test")],
            "updatedAt": "2026-01-01T00:00:00Z",
            "closingIssuesReferences": [
                {"number": 94, "repository": {"name": "r", "owner": {"login": "o"}}}
            ],
        }
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([pr], f)

    def check_issue(self):
        """Once origin/main has landed, the linked issue is closed, whatever fails after."""
        if self.real_git("rev-parse", "main", cwd=self.origin) == self.tip:
            self.assertIn("issue close 94 --repo o/r --reason completed", self.calls())

    def finish_landed(self, *args):
        """Close again where it failed on w; once on main, up and prune finish it."""
        if self.current() == "w":
            self.assertEqual(self.wl(*args)[0], 0)
        else:
            self.assertEqual(self.wl("up")[0], 0)
            self.assertEqual(self.wl("prune", "--no-gh", "--apply")[0], 0)

    def finish_discard(self):
        """Discard again, back on w where it failed on main."""
        self.assertEqual(self.wl("branch", "w")[0], 0)
        self.assertEqual(self.wl("close", "--no-merge", "--apply")[0], 0)

    def test_pr(self):
        self.walk(self.setup_proposed, "pr", "--apply")

    def test_checks(self):
        self.walk(self.setup_approved, "checks")

    def test_close(self):
        args = ("close", "--apply")
        again = lambda: self.finish_landed(*args)
        self.walk(self.setup_proposed, *args, check=self.check_issue, again=again)

    def test_close_on_review(self):
        args = ("close", "--review", "--apply")
        again = lambda: self.finish_landed(*args)
        self.walk(self.setup_approved, *args, check=self.check_issue, again=again)

    def test_close_without_gh(self):
        args = ("close", "--no-gh", "--apply")
        self.walk(self.setup_proposed, *args, again=lambda: self.finish_landed(*args))

    def test_close_once_landed(self):
        self.walk(self.setup_landed, "close", again=lambda: self.finish_landed("close"))

    def test_a_discard(self):
        args = ("close", "--no-merge", "--apply")
        self.walk(self.setup_proposed, *args, again=self.finish_discard)


class UpFaults(FaultCase):
    """up, which fast-forwards, resets, joins and leaves."""

    def setup_behind(self):
        self.real_git("push", "-q", "-u", "origin", "w")
        self.commit_on("w", "g", "Add g [w]")

    def setup_diverged(self):
        self.setup_behind()
        self.commit("h", "h\n", "Local h [w]")

    def setup_join_behind(self):
        self.real_git("push", "-q", "origin", "main:v")
        self.real_git("branch", "-q", "v", "main")
        self.commit_on("v", "g", "Add g [v]")
        self.real_git("switch", "-q", "main")

    def setup_leave_carrying_edit(self):
        self.commit("f", "b\n", "Say b [w]")
        self.real_git("push", "-q", "-u", "origin", "w", "w:main")
        self.real_git("push", "-q", "origin", "--delete", "w")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("carried edit\n")

    def check_edit(self):
        with open(os.path.join(self.repo, "f")) as f:
            self.assertEqual(f.read(), "carried edit\n")

    def finish_leaving(self):
        self.assertEqual(self.wl("up")[0], 0)
        self.check_edit()

    def test_up_fast_forwarding(self):
        self.walk(self.setup_behind, "up")

    def test_up_resetting(self):
        self.walk(self.setup_diverged, "up", "--apply")

    def test_up_joining(self):
        self.walk(self.setup_join_behind, "up", "v")

    def test_up_leaving(self):
        setup = self.setup_leave_carrying_edit
        self.walk(setup, "up", check=self.check_edit, again=self.finish_leaving)


class UndoFaults(FaultCase):
    """undo, after ready and a first push. Each fault leaves a slot whose undo goes on to what
    undo was to leave, or back from it."""

    # Its lease is one of what it puts back.
    FORGIVEN = (
        *("update-ref refs/wl/undo/", "update-ref -d refs/remotes/", "-upstream"),
        *("hash-object", "commit-tree"),
    )

    def setup_ready(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("g", "g\n", "fixup", f"--fixup={first}")
        self.real_git("push", "-q", "-u", "origin", "w")
        self.real_git("update-ref", "refs/wl/lease/w", "origin/w")
        self.before = self.refs()
        self.assertEqual(self.wl("ready", "--no-gh", "--apply")[1][-1], "w pushed")

    def setup_first_push(self):
        self.commit("f", "b\n", "Say b [w]")
        self.before = self.refs()
        self.assertEqual(self.wl("push")[1][-1], "w pushed")

    def refs(self):
        """w, origin's w and the lease."""
        each = ("for-each-ref", "--format=%(objectname)")
        return (
            self.real_git("rev-parse", "w"),
            self.real_git(*each, "refs/heads/w", cwd=self.origin),
            self.real_git(*each, "refs/wl/lease/w"),
        )

    def finish(self):
        for _ in range(2):
            if self.refs() != self.before:
                self.assertEqual(self.wl("undo", "--apply")[0], 0)
        self.assertEqual(self.refs(), self.before)

    def test_undo(self):
        args = ("undo", "--apply")
        self.walk(self.setup_ready, *args, forgiven=self.FORGIVEN, again=self.finish)

    def test_undo_after_a_first_push(self):
        args = ("undo", "--apply")
        self.walk(self.setup_first_push, *args, forgiven=self.FORGIVEN, again=self.finish)


class GraftFaults(FaultCase):
    """graft, which opens the workline on origin before it is here."""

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

    def finish(self):
        """Switch to x where origin has it whole, else delete it there and graft again."""
        at = self.real_git(
            "for-each-ref", "--format=%(objectname)", "refs/heads/x", cwd=self.origin
        )
        if at == self.head:
            self.assertEqual(self.wl("branch", "x")[0], 0)
            return
        if at:
            self.real_git("push", "-q", "origin", "--delete", "x")
        self.assertEqual(self.wl("graft", "3", "x", "--apply")[0], 0)

    def test_graft(self):
        self.walk(self.setup_graft, "graft", "3", "x", "--apply", again=self.finish)


class CheckoutFaults(FaultCase):
    """The commands on what is checked out: inspections, push, branch, sign, fixup, reset,
    treeat and prune."""

    def setup_pushed(self):
        """w with a pushed commit, one to push and an uncommitted change."""
        self.commit("f", "b\n", "Say b [w]")
        self.real_git("push", "-q", "-u", "origin", "w")
        self.commit("g", "g\n", "Say g [w]")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")

    def setup_rewritten(self):
        self.commit("f", "b\n", "Say b [w]")
        self.real_git("push", "-q", "-u", "origin", "w")
        self.real_git("update-ref", "refs/wl/lease/w", "origin/w")
        self.real_git("commit", "-q", "--amend", "-m", "Say c [w]")

    def setup_staged(self):
        self.commit("f", "b\n", "Say b [w]")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("c\n")
        self.real_git("add", "f")

    def setup_unsigned(self):
        self.commit("f", "b\n", "Unsigned [w]", "--no-gpg-sign")
        self.real_git("push", "-q", "-u", "origin", "w")

    def setup_dirty(self):
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")

    def setup_origin_has_v(self):
        self.real_git("push", "-q", "origin", "main:v")
        self.commit_on("v", "g", "Say v [v]")

    def setup_landed(self):
        self.commit("f", "b\n", "Say b [w]")
        self.real_git("push", "-q", "-u", "origin", "w", "w:main")
        self.real_git("switch", "-q", "main")

    def walk_each(self, setup, *commands):
        for command in commands:
            self.walk(setup, *command.split())
            self.fresh()

    def test_inspections_of_the_diff(self):
        self.walk_each(self.setup_pushed, "files", "ds", "ds --json", "patch", "dirty")

    def test_inspections_of_commits(self):
        commands = ("worklog", "worklog --json", "history", "news", "news --json")
        self.walk_each(self.setup_pushed, *commands)

    def test_inspections_of_branches(self):
        self.walk_each(self.setup_pushed, "status --no-gh", "tips", "branches --no-gh")

    def test_push(self):
        self.walk(self.setup_pushed, "push")

    def test_a_push_over_the_lease(self):
        self.walk(self.setup_rewritten, "push", "--apply")

    def test_branch(self):
        # Offline, v opens from what was last fetched (test_sync.Branch).
        self.walk(self.setup_origin_has_v, "branch", "v", apart=("ls-remote",))
        self.fresh()
        self.walk_each(self.setup_origin_has_v, "branch --remote v")

    def test_sign(self):
        self.walk(self.setup_unsigned, "sign", "--apply")

    def test_fixup(self):
        self.walk(self.setup_staged, "fixup")

    def test_reset(self):
        self.walk(self.setup_dirty, "reset", "--apply")

    def test_treeat(self):
        self.walk(self.setup_landed, "treeat", "--tip", "main^")

    def test_prune(self):
        self.walk(self.setup_landed, "prune", "--no-gh", "--apply")


if __name__ == "__main__":
    unittest.main()
