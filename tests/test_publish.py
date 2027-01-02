"""Tests for publishing and review commands."""

import json
import os
import subprocess
import time
import unittest

from tests.fixture import (
    FORK_GH,
    PR_OPEN_GH,
    STATUS_GH,
    STEP_GH,
    WL,
    PullRequestCase,
    SandboxCase,
    check_run,
    review,
)


class Ready(SandboxCase):
    """ready lists the fold it would make, and tries it aside first."""

    def ready(self):
        self.git("push", "-q", "-u", "origin", "w")
        head = self.git("rev-parse", "HEAD")
        got = self.wl("ready")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
        return got

    def test_a_clean_fold_is_listed(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("g", "g\n", "Add g [w #3]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        code, out = self.ready()
        self.assertRegex(out[1], r"^fold [0-9a-f]+ fixup! Say b \[w\]$")
        self.assertEqual((code, out[-1]), (0, "w ready (dry-run)"))

    def test_a_subject_with_no_workline_tag_is_listed(self):
        self.commit("f", "b\n", "Say b [#3]")
        self.commit("g", "g\n", "Add g [w]")
        code, out = self.ready()
        self.assertRegex(out[1], r"^tag [0-9a-f]+ Say b \[#3\]$")
        replaced = ["origin Add g [w]", "origin Say b [#3]", "local Add g [w]"]
        self.assertEqual(out[2:-3], [*replaced, "local Say b [w #3]"])
        done = [f"w {step} (dry-run)" for step in ("signed", "pushed", "ready")]
        self.assertEqual((code, out[-3:]), (0, done))

    def test_a_fold_with_no_worktree_says_so(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        env = self.failing_hook("post-checkout")
        code, out = self.wl("ready", "--local", env=env)
        self.assertEqual((code, out[-1]), (1, "worktree failed"))
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)

    def test_ready_handles_abbreviated_rebase_commands_instruction_format_and_unsigned_dry_run(
        self,
    ):
        self.commit("f", "b\n", "Say b")
        self.git("commit", "-q", "--allow-empty", "-m", "amend! Say b", "-m", "Say b better")
        target = self.commit("g", "g\n", "Add g")
        self.git("rm", "-q", "g")
        self.git("commit", "-q", f"--fixup={target}")
        self.commit("g", "g2\n", "fixup", f"--fixup={target}")
        n = int(self.env["GIT_CONFIG_COUNT"])
        exotic = {
            "GIT_CONFIG_COUNT": str(n + 2),
            f"GIT_CONFIG_KEY_{n}": "rebase.abbreviateCommands",
            f"GIT_CONFIG_VALUE_{n}": "true",
            f"GIT_CONFIG_KEY_{n + 1}": "rebase.instructionFormat",
            f"GIT_CONFIG_VALUE_{n + 1}": "%s (%an)",
        }
        # Dry-run emptying-then-refilling fixup must not require the signing key.
        key = os.path.join(self.dir, "key")
        with open(key, "rb") as f:
            saved_key = f.read()
        os.remove(key)
        code, out = self.wl("ready", "--local", env=exotic)
        self.assertEqual((code, out[-1]), (0, "w folded (dry-run)"), self.stderr)
        with open(key, "wb") as f:
            f.write(saved_key)
        os.chmod(key, 0o600)
        code, out = self.wl("ready", "--local", "--apply", env=exotic)
        self.assertEqual((code, out[-1]), (0, "w folded"), self.stderr)
        self.assertEqual(
            self.git("log", "--reverse", "--format=%s", "origin/main..HEAD").splitlines(),
            ["Say b better [w]", "Add g [w]"],
        )

    def test_apply_folds_and_tags_in_one_rewrite(self):
        first = self.commit("f", "b\n", "Say b [#3]")
        self.commit("g", "g\n", "Add g")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"))
        self.assertEqual(
            self.git(
                "log", "--reverse", "--format=%s %G?", "origin/main..origin/w"
            ).splitlines(),
            ["Say b [w #3] G", "Add g [w] G"],
        )
        self.assertEqual(self.git("show", "origin/w:f"), "c")

    def test_body_lines_starting_with_a_hash_are_kept(self):
        self.commit("f", "b\n", "Say b\n\n#1 b")
        self.commit("g", "g\n", "Add g [w]")
        self.commit("h", "h\n", "Add h [w]\n\n#2 h")
        self.git("commit", "-q", "--allow-empty", "-m", "amend! Add g [w]\n\nAdd i\n\n#3 i")
        self.git("commit", "-q", "--allow-empty", "-m", "squash! Add h [w]\n\n#4 h")
        code, out = self.wl("ready", "--local", "--apply")
        self.assertEqual((code, out[-1]), (0, "w folded"), self.stderr)
        self.assertEqual(
            self.git("log", "--reverse", "--format=%B", "origin/main.."),
            "Say b [w]\n\n#1 b\n\nAdd i [w]\n\n#3 i\n\nAdd h [w]\n\n#2 h\n\n#4 h",
        )

    def test_an_empty_tagged_signed_commit_before_an_unsigned_one_stays_as_it_is(self):
        before = {"GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
        self.git("commit", "-q", "--allow-empty", "-m", "Empty [w]", env=before)
        kept = self.git("rev-parse", "HEAD")
        self.commit("g", "g\n", "Add g [w]", "--no-gpg-sign")
        code, out = self.wl("ready", "--local", "--apply")
        self.assertEqual((code, out[-1]), (0, "w folded"), self.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD~1"), kept)

    def test_an_amended_message_is_tagged_too(self):
        self.commit("f", "b\n", "Say b")
        self.git("commit", "-q", "--allow-empty", "-m", "amend! Say b", "-m", "Say b better")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        self.assertFalse([line for line in self.ready()[1] if line.startswith("tag ")])
        self.assertEqual(self.wl("ready", "--apply")[1][-1], "w ready")
        self.assertEqual(
            self.git("log", "--format=%s", "origin/main..origin/w"), "Say b better [w]"
        )

    def test_a_conflicting_fold_names_its_step_and_stops(self):
        first = self.commit("f", "b\n", "Say b")
        self.commit("f", "c\n", "Say c")
        self.commit("f", "d\n", "fixup", f"--fixup={first}")
        code, out = self.ready()
        self.assertEqual(code, 1)
        self.assertRegex(out[-2], r"^fold fixup [0-9a-f]+ fixup! Say b$")
        self.assertEqual(out[-1], "w conflicts, rebase by hand")

    def test_a_cancelling_fixup_drops_its_emptied_commit(self):
        self.commit("keep", "k\n", "Keep k [w]")
        first = self.commit("f", "b\n", "Say b [w]")
        second = self.commit("g", "g\n", "Add g [w]")
        self.commit("f", "a\n", "fixup", f"--fixup={first}")
        self.git("rm", "-q", "g")
        self.git("commit", "-q", f"--fixup={second}")
        self.assertEqual(self.ready()[1][-1], "w ready (dry-run)")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"), self.stderr)
        self.assertEqual(
            self.git("log", "--format=%s %G?", "origin/main..origin/w").splitlines(),
            ["Keep k [w] G"],
        )

    def test_fixups_cancelling_every_commit_are_refused_without_pushing(self):
        first = self.commit("f", "b\n", "Say b [w]")
        tip = self.commit("f", "a\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        before_reflog = self.git("reflog", "show", "--format=%H", "refs/heads/w")
        msg = "w empty after fold, close --no-merge to discard"
        code, out = self.wl("ready")
        self.assertEqual((code, out[-1]), (1, msg))
        self.assertEqual(self.git("rev-parse", "HEAD"), tip)
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (1, msg))
        self.assertEqual(self.git("rev-parse", "HEAD"), tip)
        self.assertEqual(self.git("rev-parse", "origin/w"), tip)
        self.assertEqual(
            self.git("reflog", "show", "--format=%H", "refs/heads/w"), before_reflog
        )

    def test_a_workline_with_a_merge_commit_is_not_folded(self):
        other = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Main m", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        self.git("fetch", "-q", "origin")
        self.git("merge", "-q", "--no-ff", "origin/main", "-m", "Merge main")
        code, out = self.wl("ready", "--local", "--apply")
        self.assertEqual((code, out[-1]), (1, "w has merge commits, rebase it"))
        self.git("rebase", "-q", "origin/main")
        code, out = self.wl("ready", "--local", "--apply")
        self.assertEqual((code, out[-1]), (0, "-"))

    def test_a_cancelling_fixup_followed_by_another_fixup_keeps_its_target(self):
        self.commit("keep", "k\n", "Keep k [w]")
        target = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "a\n", "fixup", f"--fixup={target}")
        self.commit("f", "c\n", "fixup", f"--fixup={target}")
        self.assertEqual(self.ready()[1][-1], "w ready (dry-run)")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"), self.stderr)
        self.assertEqual(
            self.git(
                "log", "--reverse", "--format=%s %G?", "origin/main..origin/w"
            ).splitlines(),
            ["Keep k [w] G", "Say b [w] G"],
        )
        self.assertEqual(self.git("show", "origin/w:f"), "c")

    def test_a_conflicting_amend_names_its_step(self):
        first = self.commit("f", "b\n", "Say b")
        self.commit("f", "c\n", "Say c")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("d\n")
        self.git("add", "f")
        self.git("commit", "-q", f"--fixup=amend:{first}")
        code, out = self.ready()
        self.assertEqual(code, 1)
        self.assertRegex(out[-2], r"^fold fixup [0-9a-f]+ amend! Say b$")
        self.assertEqual(out[-1], "w conflicts, rebase by hand")

    def test_a_fold_git_cannot_start_in_place_fails_with_its_error(self):
        first = self.commit("g", "g\n", "Add g [w]")
        self.git("rm", "-q", "g")
        self.git("commit", "-q", "-m", "Drop g [w]")
        self.commit("f", "b\n", "fixup", f"--fixup={first}")
        self.ready()
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("untracked\n")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (1, "w not rebased"))
        self.assertIn("untracked working tree files would be overwritten", self.stderr)
        self.assertNotIn("no rebase in progress", self.stderr)

    def marks(self, rev="HEAD"):
        """Each commit of rev over origin/main, as `<subject> <signature>`, oldest first."""
        log = self.git("log", "--reverse", "--format=%s %G?", f"origin/main..{rev}")
        return log.splitlines()

    def test_unsigned_commits_are_listed_and_signed_from_the_first(self):
        self.env["GIT_COMMITTER_DATE"] = "2026-01-01T00:00:00Z"  # so a rewrite differs
        kept = self.commit("f", "b\n", "Say b [w]")
        body = "Add g [w]\n\n#3 stays a line of the body"
        first = self.commit("g", "g\n", body, "--no-gpg-sign")
        self.commit("h", "h\n", "Add h [w]")
        last = self.commit("i", "i\n", "Add i [w]", "--no-gpg-sign")
        del self.env["GIT_COMMITTER_DATE"]
        code, out = self.ready()
        signs = [f"sign {first[:7]} Add g [w]", f"sign {last[:7]} Add i [w]"]
        done = ["w signed", "w pushed", "w ready"]
        names = ("Add i [w]", "Add h [w]", "Add g [w]")
        replaced = [f"{side} {name}" for side in ("origin", "local") for name in names]
        dry = [f"{d} (dry-run)" for d in done]
        self.assertEqual((code, out[1:]), (0, [*signs, *replaced, *dry]))
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[1:]), (0, [*signs, *done]), self.stderr)
        self.assertEqual(
            self.marks("origin/w"),
            ["Say b [w] G", "Add g [w] G", "Add h [w] G", "Add i [w] G"],
        )
        self.assertEqual(self.git("rev-parse", "HEAD~3"), kept)
        self.assertEqual(self.git("log", "-1", "--format=%B", "HEAD~2"), body)
        self.assertEqual(self.wl("ready", "--local"), (0, ["-"]))

    def test_unsigned_fixups_are_folded_into_signed_commits(self):
        kept = self.commit("f", "b\n", "Say b [w]")
        target = self.commit("g", "g\n", "Add g [w]")
        self.commit("h", "h\n", "Add h [w]")
        self.commit("g", "g2\n", "fixup", "--no-gpg-sign", f"--fixup={target}")
        message = ("-m", "amend! Add h [w]", "-m", "Add h better [w]")
        self.git("commit", "-q", "--allow-empty", "--no-gpg-sign", *message)
        code, out = self.wl("ready", "--local", "--apply")
        self.assertEqual((code, out[-2:]), (0, ["w signed", "w folded"]), self.stderr)
        self.assertFalse([line for line in out if line.startswith("sign ")])
        self.assertEqual(self.marks(), ["Say b [w] G", "Add g [w] G", "Add h better [w] G"])
        self.assertEqual(self.git("rev-parse", "HEAD~2"), kept)

    def test_an_unsigned_commit_its_fixup_cancels_leaves_the_one_before_as_it_is(self):
        kept = self.commit("f", "b\n", "Say b [w]")
        target = self.commit("g", "g\n", "Add g [w]", "--no-gpg-sign")
        self.commit("h", "h\n", "Add h [w]", "--no-gpg-sign")
        self.git("rm", "-q", "g")
        self.git("commit", "-q", "--no-gpg-sign", f"--fixup={target}")
        code, out = self.wl("ready", "--local", "--apply")
        self.assertEqual((code, out[-1]), (0, "w folded"), self.stderr)
        self.assertEqual(self.marks(), ["Say b [w] G", "Add h [w] G"])
        self.assertEqual(self.git("rev-parse", "HEAD~1"), kept)

    def test_a_key_that_cannot_sign_leaves_the_workline_as_it_was(self):
        tip = self.commit("f", "b\n", "Say b [w]", "--no-gpg-sign")
        os.remove(os.path.join(self.dir, "key"))
        self.assertEqual(self.ready()[1][-1], "w ready (dry-run)")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (1, "w not rebased"))
        self.assertIn("failed to write commit object", self.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), tip)
        self.assertEqual(self.git("rev-parse", "origin/w"), tip)

    def test_a_workline_not_on_origin_main_is_refused(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        other = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Main m", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        self.assertEqual(self.wl("ready"), (1, ["w not on origin/main, rebase it"]))

    def test_a_fold_over_what_origin_has_that_it_lacks_is_refused(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Say c [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        code, out = self.wl("ready", "--no-gh")
        self.assertEqual((code, out[-1]), (1, self.refused("never up")))
        self.assertRegex(out[-2], r"^origin [0-9a-f]+ Say c \[w\]$")

    def test_a_dirty_apply_is_refused(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "-u", "origin", "w")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("d\n")
        code, out = self.wl("ready", "--no-gh", "--apply")
        self.assertEqual((code, out[0], out[-1]), (1, "warning: dirty checkout!", "dirty"))

    def test_an_open_pull_request_with_no_origin_ref_is_refused(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "origin", "w")
        self.git("config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main")
        self.git("update-ref", "-d", "refs/remotes/origin/w")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        for args in ((), ("--individual",)):
            code, out = self.wl("ready", "--apply", *args)
            self.assertEqual((code, out[-1]), (1, "#5 open with no origin/w, fetch it"))

    def test_a_workline_ahead_or_rewritten_within_the_lease_is_pushed(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        self.commit("g", "g\n", "Add g [w]")
        self.assertEqual(self.wl("ready", "--apply")[1][-2:], ["w pushed", "w ready"])
        self.git("commit", "-q", "--amend", "-m", "Add g again [w]")
        self.assertEqual(self.wl("ready", "--apply")[1][-2:], ["w pushed", "w ready"])
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))
        self.assertEqual(self.wl("ready")[1][-1], "w ready (dry-run)")

    def test_a_local_fold_is_pushed_by_the_next_ready(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.wl("ready", "--local", "--apply")[1][-1], "w folded")
        code, out = self.wl("ready")
        listed = ["origin fixup! Say b [w]", "origin Say b [w]", "local Say b [w]"]
        self.assertEqual(
            (code, out[1:]), (0, [*listed, "w pushed (dry-run)", "w ready (dry-run)"])
        )
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-2:]), (0, ["w pushed", "w ready"]))
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))

    def test_a_fold_stays_on_the_main_it_checked_when_a_fetch_moves_it(self):
        main = self.git("rev-parse", "origin/main")
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        moved = self.git("commit-tree", "-p", main, "-m", "Main m", f"{main}^{{tree}}")
        # gh pr list runs once ready has checked the workline is on origin/main.
        fetch = f'[ "$2" != list ] || git update-ref refs/remotes/origin/main {moved}\n'
        with open(os.path.join(self.dir, "bin", "gh"), "a") as f:
            f.write(fetch)
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w ready"), self.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), moved)
        self.assertEqual(self.git("rev-parse", "HEAD^"), main)

    def test_closes_needs_gh(self):
        self.commit("f", "b\n", "Say b [w]")
        for mode in ("--no-gh", "--local"):
            code, out = self.wl("ready", mode, "--closes", "7")
            self.assertEqual((code, out), (1, ["ready --closes needs gh, drop GH=0"]))
        self.assertEqual(self.wl("ready", "--local", "--closes", "")[0], 0)

    def test_apply_runs_no_hook_and_takes_a_temp_path_with_a_space(self):
        self.commit("f", "b\n", "Say b")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        tmp = os.path.join(self.dir, "a b")
        os.makedirs(tmp)
        env = {**self.failing_hook("commit-msg"), "TMPDIR": tmp}
        code, out = self.wl("ready", "--apply", env=env)
        self.assertEqual((code, out[-1]), (0, "w ready"), self.stderr)
        self.assertEqual(self.git("log", "-1", "--format=%s", "origin/w"), "Say b [w]")

    def test_dirty_checkout_warns_including_untracked_files(self):
        with open(os.path.join(self.repo, "new"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(self.wl("ready"), (0, ["warning: dirty checkout!", "-"]))
        self.commit("f", "b\n", "Say b")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        code, out = self.wl("ready")
        self.assertEqual(
            (code, out[0], out[-1]), (0, "warning: dirty checkout!", "w ready (dry-run)")
        )
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[0], out[-1]), (0, "warning: dirty checkout!", "w ready"))


class Individual(SandboxCase):
    """ready --individual moves the pull request through each commit not yet checked, the gh
    of tests/step_gh.py running checks on each head it is moved to."""

    gh = STEP_GH

    def push(self, at="w", checked=()):
        """Push at as w, saving the lease. GitHub has checked the commits checked, and at."""
        self.git("push", "-q", "origin", f"{at}:refs/heads/w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        with open(os.path.join(self.dir, "bin", "checked"), "w") as f:
            f.writelines(f"{sha}\n" for sha in [*checked, self.git("rev-parse", at)])

    def checked(self):
        """The commits GitHub checked, in order."""
        with open(os.path.join(self.dir, "bin", "checked")) as f:
            return f.read().split()

    def edits(self):
        """The bodies pr edit wrote, and the origin commit each one saw."""
        path = os.path.join(self.dir, "bin", "edits")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [json.loads(line) for line in f]

    def ready(self, *args, env=None):
        return self.wl("ready", "--individual", *args, env=env)

    def test_a_checked_commit_to_sign_is_stepped_through_again(self):
        kept = self.commit("g", "g\n", "Add g [w]")
        before = {"GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
        self.git(
            "commit", "-q", "--allow-empty", "--no-gpg-sign", "-m", "Say h [w]", env=before
        )
        self.push(checked=[kept])
        steps = [line for line in self.ready()[1] if line.startswith("step ")]
        self.assertEqual(steps, ["step Say h [w]"])
        self.assertEqual(self.ready("--apply")[1][-3:], [*steps, "1 passed", "w ready"])

    def test_with_no_pull_request_it_opens_ready_and_walks_it(self):
        self.commit("g", "g\n", "Add g [w]")
        self.commit("h", "h\n", "Add h [w]")
        open(os.path.join(self.dir, "bin", "none"), "w").close()
        steps = ["step Add g [w]", "step Add h [w]"]
        self.assertEqual(
            self.ready(), (0, ["w opened for review (dry-run)", *steps, "w ready (dry-run)"])
        )
        opened = ["https://github.com/o/r/pull/5", "w opened for review"]
        self.assertEqual(
            self.ready("--apply", "--closes", "7"),
            (0, [*opened, "step Add h [w]", "1 passed", "w ready"]),
        )
        self.assertIn("pr create --base main", self.calls())
        self.assertNotIn("--draft", "\n".join(self.calls()))
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))
        self.assertEqual(
            [e["body"] for e in self.edits()], ["- Add g [w]\n- Add h [w]\nCloses #7"]
        )

    def test_with_no_pull_request_and_origin_at_main_it_pushes_before_opening(self):
        self.commit("g", "g\n", "Add g [w]")
        self.commit("h", "h\n", "Add h [w]")
        self.push("main")
        open(os.path.join(self.dir, "bin", "none"), "w").close()
        opened = ["https://github.com/o/r/pull/5", "w opened for review"]
        self.assertEqual(
            self.ready("--apply"), (0, [*opened, "step Add h [w]", "1 passed", "w ready"])
        )
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))

    def test_with_no_pull_request_a_failed_push_or_open_stops_it(self):
        self.commit("g", "g\n", "Add g [w]")
        open(os.path.join(self.dir, "bin", "none"), "w").close()
        self.refusing_origin()
        self.assertEqual(
            self.ready("--apply", env={"FAILS": "api graphql 1"}), (1, ["gh failed"])
        )
        self.assertEqual(self.ready("--apply", env={"REFUSE": "w"}), (1, ["push failed"]))
        self.assertEqual(
            self.ready("--apply", env={"FAILS": "pr create 1"}), (1, ["gh failed"])
        )
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))

    def test_with_no_pull_request_it_opens_with_pending_tasks_before_the_first_check(self):
        self.commit("g", "g\n", "Add g breaks [w]")
        self.commit("h", "h\n", "Add h [w]")
        open(os.path.join(self.dir, "bin", "none"), "w").close()
        code, _out = self.ready("--apply", "--closes", "7")
        self.assertEqual(code, 1)
        with open(os.path.join(self.dir, "bin", "body")) as f:
            self.assertEqual(f.read(), "- [ ] Add g breaks [w]\n- [ ] Add h [w]\nCloses #7")
        self.assertEqual(self.edits(), [])

    def test_with_no_pull_request_it_opens_ready_at_origin(self):
        self.commit("g", "g\n", "Add g [w]")
        self.push()
        open(os.path.join(self.dir, "bin", "none"), "w").close()
        opened = ["https://github.com/o/r/pull/5", "w opened for review"]
        self.assertEqual(self.ready("--apply"), (0, [*opened, "w ready"]))

    def test_with_no_pull_request_a_rewritten_origin_is_pushed_before_opening(self):
        first = self.commit("g", "g\n", "Add g [w]")
        self.commit("g", "g2\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        stale = self.git("rev-parse", "origin/w")
        open(os.path.join(self.dir, "bin", "none"), "w").close()
        self.refusing_origin()
        code, out = self.ready("--apply", env={"REFUSE": "w"})
        self.assertEqual((code, out[-1]), (1, "push failed"))
        self.assertNotIn("pr create", self.calls())
        code, out = self.ready("--apply")
        self.assertEqual((code, out[-2:]), (0, ["w opened for review", "w ready"]))
        self.assertEqual(self.checked(), [self.git("rev-parse", "HEAD")])
        self.assertNotIn(stale, self.checked())

    def test_closes_stays_on_an_open_pull_request_that_stops_mid_walk(self):
        self.commit("g", "g\n", "Add g breaks [w]")
        self.push()
        code, _out = self.ready("--apply", "--closes", "7")
        self.assertEqual(code, 1)
        self.assertEqual(self.edits()[-1]["body"], "- [ ] Add g breaks [w]\nCloses #7")

    def test_it_needs_gh(self):
        self.assertEqual(
            self.ready("--no-gh"), (1, ["ready --individual needs gh, drop GH=0"])
        )

    def test_its_environment_form_yields_to_a_local_ready(self):
        self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "fixup! Say b [w]")
        out = self.wl("ready", "--local", "--apply", env={"INDIVIDUAL": "1"})
        self.assertEqual(out[1][-1], "w folded")
        self.assertEqual(self.git("log", "--format=%s", "origin/main..HEAD"), "Say b [w]")

    def test_the_dry_run_lists_the_commits_not_checked(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("g", "g\n", "Add g [w]")
        tip = self.commit("h", "h\n", "Add h [w]")
        self.push(checked=[first])
        self.assertEqual(self.ready(), (0, ["#5 u", "step Add g [w]", "w ready (dry-run)"]))
        self.assertEqual(self.git("rev-parse", "origin/w"), tip)
        self.assertEqual(self.edits(), [])

    def test_a_commit_whose_test_only_skipped_is_not_checked(self):
        idle = self.commit("f", "b\n", "Say b, idle [w]")
        self.commit("g", "g\n", "Add g [w]")
        self.push(checked=[idle])
        self.assertEqual(self.ready()[1][1:-1], ["step Say b, idle [w]"])

    def test_apply_checks_each_commit_then_returns_to_the_tip(self):
        first = self.commit("f", "b\n", "Say b [w]")
        second = self.commit("g", "g\n", "Add g [w]")
        tip = self.commit("h", "h\n", "Add h [w]")
        self.push()
        self.assertEqual(
            self.ready("--apply"),
            (
                0,
                [
                    "#5 u",
                    "step Say b [w]",
                    "1 passed",
                    "step Add g [w]",
                    "1 passed",
                    "w ready",
                ],
            ),
        )
        self.assertEqual(self.checked(), [tip, first, second])
        self.assertEqual(self.git("rev-parse", "origin/w"), tip)
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), tip)
        self.assertIn("pr ready 5", self.calls())

    def test_it_stops_at_the_first_failing_commit(self):
        self.commit("f", "b\n", "Say b [w]")
        broken = self.commit("g", "g\n", "Add g, breaks [w]")
        tip = self.commit("h", "h\n", "Add h [w]")
        self.push()
        code, out = self.ready("--apply")
        short = self.git("rev-parse", "--short", broken)
        self.assertEqual((code, out[-1]), (1, f"w stopped at {short}, checks failed: Test"))
        self.assertEqual(self.git("rev-parse", "origin/w"), broken)
        self.assertEqual(self.git("rev-parse", "HEAD"), tip)
        self.assertEqual([c for c in self.calls() if c.startswith("pr ready")], ["pr ready 5"])

    def test_each_step_says_how_many_checks_passed_and_were_skipped(self):
        self.commit("f", "b\n", "Say b, idle [w]")
        self.commit("g", "g\n", "Add g [w]")
        self.push()
        self.assertEqual(
            self.ready("--apply")[1][-3:],
            ["step Say b, idle [w]", "0 passed, 1 skipped", "w ready"],
        )

    def test_a_step_with_no_checks_and_no_workflows_says_so(self):
        self.commit("f", "b\n", "Say b, skips [w]")
        self.commit("g", "g\n", "Add g [w]")
        self.push()
        self.assertEqual(
            self.ready("--apply")[1][-3:], ["step Say b, skips [w]", "no checks", "w ready"]
        )

    def test_a_commit_not_checked_stops_it_only_where_it_has_workflows(self):
        self.commit("f", "b\n", "Say b, skips [w]")
        os.makedirs(os.path.join(self.repo, ".github", "workflows"))
        unchecked = self.commit(".github/workflows/ci.yml", "on: push\n", "Add ci, skips [w]")
        self.commit("g", "g\n", "Add g [w]")
        self.push()
        code, out = self.ready("--apply")
        short = self.git("rev-parse", "--short", unchecked)
        self.assertEqual(
            (code, out[-2:]),
            (
                1,
                [
                    "step Add ci, skips [w]",
                    f"w stopped at {short}, no checks, its workflows have not run",
                ],
            ),
        )
        self.assertEqual(self.git("rev-parse", "origin/w"), unchecked)

    def test_it_waits_for_the_checks_of_the_tip_before_it_moves_it(self):
        first = self.commit("f", "b\n", "Say b [w]")
        tip = self.commit("g", "g\n", "Add g [w]")
        self.push()
        with open(os.path.join(self.dir, "bin", "running"), "w") as f:
            f.write(tip)
        self.assertEqual(
            self.ready("--apply")[1][-3:], ["step Say b [w]", "1 passed", "w ready"]
        )
        gh = [c for c in self.calls() if c.startswith(("pr checks", "api graphql"))]
        self.assertEqual(gh, ["pr checks 5 --watch", "api graphql -F owner={owner}"])
        self.assertEqual(self.checked(), [tip, first])
        self.assertEqual(self.git("rev-parse", "origin/w"), tip)

    def test_it_goes_on_from_the_commit_it_stopped_at(self):
        first = self.commit("f", "b\n", "Say b [w]")
        second = self.commit("g", "g\n", "Add g [w]")
        tip = self.commit("h", "h\n", "Add h [w]")
        self.push(at=first)
        self.assertEqual(
            self.ready("--apply")[1][-5:],
            ["step Add g [w]", "1 passed", "step Add h [w]", "1 passed", "w ready"],
        )
        self.assertEqual(self.checked(), [first, second, tip])

    def test_it_goes_on_after_a_rewrite_it_did_not_push(self):
        self.commit("f", "b\n", "Say b [w]")
        self.push()
        # As a fold whose push did not happen leaves it: origin/w the lease, HEAD its rewrite.
        self.git("commit", "-q", "--amend", "--no-edit", "--date=2026-01-02T00:00:00Z")
        self.assertEqual(
            self.ready("--apply")[1][-3:], ["step Say b [w]", "1 passed", "w ready"]
        )
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))

    def test_a_draft_is_marked_ready_before_the_steps_and_a_ready_one_stays_ready(self):
        self.commit("f", "b\n", "Say b [w]")
        self.commit("g", "g\n", "Add g [w]")
        self.push()
        self.assertEqual(self.ready("--apply")[0], 0)
        calls = self.calls()
        self.assertEqual([c for c in calls if c.startswith("pr ready")], ["pr ready 5"])
        ready = calls.index("pr ready 5")
        edit = next(i for i, c in enumerate(calls) if c.startswith("pr edit"))
        self.assertLess(ready, edit)
        # Already ready: never returned to draft while stepping.
        self.commit("h", "h\n", "Add h [w]")
        os.remove(os.path.join(self.dir, "bin", "calls"))
        self.assertEqual(self.ready("--apply")[0], 0)
        self.assertEqual([c for c in self.calls() if c.startswith("pr ready")], [])

    def test_a_fold_keeps_the_checks_of_the_commits_before_it(self):
        first = self.commit("f", "b\n", "Say b [w]")
        second = self.commit("g", "g\n", "Add g [w]")
        self.commit("g", "h\n", "fixup", f"--fixup={second}")
        self.push(checked=[first])
        self.assertEqual(self.ready()[1][-2], "step Add g [w]")
        self.assertEqual(
            self.ready("--apply")[1][-3:], ["step Add g [w]", "1 passed", "w ready"]
        )
        self.assertEqual(self.git("rev-parse", "HEAD^"), first)
        self.assertEqual(self.checked()[-1], self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))

    def test_a_tag_rewrites_and_so_checks_again(self):
        first = self.commit("f", "b\n", "Say b")
        self.commit("g", "g\n", "Add g [w]")
        self.push(checked=[first])
        self.assertEqual(
            self.ready()[1][-3:], ["step Say b [w]", "step Add g [w]", "w ready (dry-run)"]
        )

    def test_a_walk_writes_the_task_list_once_then_the_plain_list(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("g", "g\n", "Add g [w]")
        tip = self.commit("h", "h\n", "Add h [w]")
        self.push(at=first, checked=[first])
        with open(os.path.join(self.dir, "bin", "body"), "w") as f:
            f.write("Seen already\nCloses #37\n")
        task = "- [x] Say b [w]\n- [ ] Add g [w]\n- [ ] Add h [w]\nCloses #37"
        plain = "- Say b [w]\n- Add g [w]\n- Add h [w]\nCloses #37"
        self.assertEqual(
            self.ready("--apply")[1],
            ["#5 u", "step Add g [w]", "1 passed", "step Add h [w]", "1 passed", "w ready"],
        )
        self.assertEqual(
            self.edits(),
            [{"at": first, "body": task}, {"at": tip, "body": plain}],
        )

    def test_the_next_walk_rewrites_the_list_from_what_is_unchecked(self):
        self.commit("f", "b\n", "Say b [w]")
        broken = self.commit("g", "g\n", "Add g, breaks [w]")
        tip = self.commit("h", "h\n", "Add h [w]")
        self.push()
        started = "- [ ] Say b [w]\n- [ ] Add g, breaks [w]\n- [x] Add h [w]"
        later = "- [x] Say b [w]\n- [ ] Add g, breaks [w]\n- [x] Add h [w]"
        self.assertEqual(self.ready("--apply")[0], 1)
        self.assertEqual(self.ready("--apply")[0], 1)
        self.assertEqual(
            self.edits(), [{"at": tip, "body": started}, {"at": broken, "body": later}]
        )
        self.assertEqual(self.git("rev-parse", "origin/w"), broken)

    def test_nothing_unchecked_skips_the_task_list(self):
        first = self.commit("f", "b\n", "Say b [w]")
        tip = self.commit("g", "g\n", "Add g [w]")
        self.push(at=first, checked=[first, tip])
        plain = "- Say b [w]\n- Add g [w]"
        self.assertEqual(self.ready("--apply"), (0, ["#5 u", "w ready"]))
        self.assertEqual(self.edits(), [{"at": tip, "body": plain}])


class IndividualStops(SandboxCase):
    """ready --individual stops where gh or origin fails it, and says so."""

    gh = STEP_GH
    push = Individual.push
    edits = Individual.edits

    def setUp(self):
        super().setUp()
        self.first = self.commit("f", "b\n", "Say b [w]")
        self.commit("g", "g\n", "Add g [w]")
        self.push(at=self.first, checked=[self.first])

    def ready(self, *args, env=None):
        """ready --individual --apply, counting gh's calls from 0."""
        calls = os.path.join(self.dir, "bin", "calls")
        if os.path.exists(calls):
            os.remove(calls)
        return self.wl("ready", "--individual", "--apply", *args, env=env)

    def test_it_stops_where_gh_fails(self):
        for fails, said in (
            ("pr list 2", ["gh failed"]),
            ("api graphql 1", ["gh failed"]),
            ("pr list 3", ["step Add g [w]", "gh failed"]),
        ):
            with self.subTest(fails):
                code, out = self.ready(env={"FAILS": fails})
                self.assertEqual((code, out[-len(said) :]), (1, said))

    def test_it_stops_where_the_pull_request_is_not_at_the_step(self):
        short = self.git("rev-parse", "--short", "HEAD")
        code, out = self.ready(env={"HEADLESS": "3"})
        self.assertEqual((code, out[-2:]), (1, ["step Add g [w]", f"#5 head not at {short}"]))

    def test_it_stops_where_gh_will_not_take_it_out_of_draft(self):
        code, out = self.ready(env={"FAILS": "pr ready 1"})
        self.assertEqual((code, out[-1]), (1, "#5 still a draft"))
        self.assertEqual(self.edits(), [])
        self.assertEqual(self.git("rev-parse", "origin/w"), self.first)

    def test_it_stops_where_origin_refuses_a_step(self):
        self.refusing_origin()
        code, out = self.ready(env={"REFUSE": "w", "SAYS": "no"})
        self.assertEqual((code, out[-2:]), (1, ["step Add g [w]", "push failed"]))
        self.assertIn("pre-receive hook declined", self.stderr)
        self.assertEqual(self.git("rev-parse", "origin/w"), self.first)

    def test_an_edit_that_fails_leaves_origin_where_it_was(self):
        code, out = self.ready(env={"FAILS": "pr edit 1"})
        self.assertEqual((code, out[-1]), (1, "gh failed"))
        self.assertNotIn("step Add g [w]", out)
        self.assertEqual(self.edits(), [])
        self.assertEqual(self.git("rev-parse", "origin/w"), self.first)


class Push(SandboxCase):
    """push publishes to origin, warns of a dirty checkout, and says what origin refused."""

    def test_a_rejected_push_says_why(self):
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write("#!/bin/sh\necho not today >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (1, ["push failed"]))
        self.assertIn("not today", self.stderr)

    def test_unsigned_commits_are_refused_until_signed(self):
        self.commit("f", "b\n", "Say b [w]", "--no-gpg-sign")
        self.commit("g", "g\n", "Add g [w]")
        for args in ((), ("--apply",)):
            self.assertEqual(self.wl("push", *args), (1, ["w unsigned, sign it"]))
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/w"), "")
        self.assertEqual(self.wl("sign", "--apply"), (0, ["w signed"]))
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))

    def test_commits_on_origin_this_machine_cannot_verify_do_not_stop_it(self):
        other = self.other("main")
        self.git("switch", "-q", "-c", "w", cwd=other)
        self.git(
            "commit", "-q", "--allow-empty", "--no-gpg-sign", "-m", "Say c [w]", cwd=other
        )
        self.git("push", "-q", "origin", "w", cwd=other)
        self.git("fetch", "-q", "origin")
        self.git("merge", "-q", "--ff-only", "origin/w")
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        self.commit("f", "d\n", "Say d [w]", "--no-gpg-sign")
        self.assertEqual(self.wl("push"), (1, ["w unsigned, sign it"]))

    def test_githubs_banner_on_a_new_branch_is_said_as_pr(self):
        self.github_origin()
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["!PR", "w pushed"]))
        self.assertEqual(self.stderr, "")

    def test_other_remote_messages_pass_through_around_the_banner(self):
        self.github_origin()
        self.commit("f", "b\n", "Say b [w]")
        env = {"BEFORE": "hook says hi\\n", "AFTER": "\\nalert: x\\n"}
        self.assertEqual(self.wl("push", env=env), (0, ["!PR", "w pushed"]))
        said = [line.rstrip() for line in self.stderr.splitlines()]
        self.assertEqual(said, ["remote: hook says hi", "remote:", "remote: alert: x"])
        self.commit("f", "c\n", "Say c [w]")
        env = {"BEFORE": "\\nnote\\n\\n"}
        self.assertEqual(self.wl("push", env=env), (0, ["w pushed"]))
        said = [line.rstrip() for line in self.stderr.splitlines()]
        self.assertEqual(said, ["remote:", "remote: note", "remote:"])

    def test_remote_messages_pass_through_byte_for_byte(self):
        self.github_origin()
        self.commit("f", "b\n", "Say b [w]")
        p = subprocess.run(
            [WL, "push"],
            cwd=self.repo,
            env={**self.env, "BEFORE": "caf\\0351\\n"},
            check=False,
            capture_output=True,
        )
        self.assertEqual((p.returncode, p.stdout), (0, b"!PR\nw pushed\n"))
        self.assertEqual(p.stderr.rstrip(), b"remote: caf\xe9")

    def test_a_failed_push_says_all_origin_said(self):
        self.refusing_origin()
        self.commit("f", "b\n", "Say b [w]")
        says = "Create a pull request for 'w' on GitHub by visiting:\n  https://h/pull/new/w"
        self.assertEqual(
            self.wl("push", env={"REFUSE": "w", "SAYS": says}), (1, ["push failed"])
        )
        self.assertIn("remote: Create a pull request for 'w'", self.stderr)
        self.assertIn("remote:   https://h/pull/new/w", self.stderr)

    def test_dirty_checkout_warns_even_with_nothing_to_push(self):
        with open(os.path.join(self.repo, "new"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(self.wl("push"), (0, ["warning: dirty checkout!", "-"]))
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["warning: dirty checkout!", "w pushed"]))
        self.assertEqual(self.wl("push"), (0, ["warning: dirty checkout!", "-"]))

    def test_a_push_with_lease_origin_refuses_fails(self):
        self.refusing_origin()
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        self.git("commit", "-q", "--amend", "-m", "Say c [w]")
        self.assertEqual(
            self.wl("push", "--apply", env={"REFUSE": "w", "SAYS": "no"}), (1, ["push failed"])
        )
        self.assertIn("pre-receive hook declined", self.stderr)


class Fork(SandboxCase):
    """A fork's pull request from a branch of the same name is not the workline's."""

    gh = STATUS_GH

    def test_pr_and_ready_pass_over_it(self):
        pr = {"headRefName": "w", "number": 9, "url": "u", "isDraft": True}
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([{**pr, "isCrossRepository": True}], f)
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.wl("pr")[1][-1], "w opened as a draft (dry-run)")
        self.assertEqual(self.wl("ready"), (0, ["w opened for review (dry-run)"]))


class Pr(SandboxCase):
    """pr lists the body it would write over the open pull request's, and says why it does
    not propose."""

    def test_an_unpushed_tip_is_told_from_one_ahead_or_rewritten(self):
        self.commit("g", "g\n", "Add g [w]")
        self.assertEqual(self.wl("pr"), (1, ["w not pushed, push it"]))
        self.git("push", "-q", "-u", "origin", "w")
        self.commit("h", "h\n", "Add h [w]")
        self.assertEqual(self.wl("pr"), (1, ["w ahead of origin/w, push it"]))
        self.git("reset", "-q", "--soft", "HEAD~2")
        self.git("commit", "-q", "-m", "Add g and h [w]")
        self.assertEqual(self.wl("pr"), (1, ["w differs from origin/w, push it"]))

    def test_the_listing_holds_the_body_alone(self):
        self.commit("g", "g\n", "Add g [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.wl("pr"), (0, ["- Add g [w]", "#5 updated (dry-run)"]))

    def test_dirty_checkout_warns_even_without_commits(self):
        with open(os.path.join(self.repo, "new"), "w") as f:
            f.write("untracked\n")
        self.assertEqual(self.wl("pr"), (0, ["warning: dirty checkout!", "-"]))
        self.commit("g", "g\n", "Add g [w]")
        self.assertEqual(
            self.wl("pr"), (1, ["warning: dirty checkout!", "w not pushed, push it"])
        )
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(
            self.wl("pr"),
            (0, ["warning: dirty checkout!", "- Add g [w]", "#5 updated (dry-run)"]),
        )

    def test_a_workline_not_on_origin_main_or_unsigned_is_refused(self):
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("pr"), (0, ["-"]))
        self.git("switch", "-q", "w")
        self.commit("f", "b\n", "Say b [w]", "--no-gpg-sign")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.wl("pr"), (1, ["w unsigned, sign it"]))
        other = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Main m", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        self.assertEqual(self.wl("pr"), (1, ["w not on origin/main, rebase it"]))


class PrOpen(SandboxCase):
    """pr opens a draft; ready, with no pull request open, opens it ready for review."""

    gh = PR_OPEN_GH

    def creates(self):
        with open(os.path.join(self.dir, "bin", "calls")) as f:
            return [c for c in f.read().splitlines() if c.startswith("pr create")]

    def test_it_opens_a_draft(self):
        self.commit("g", "g\n", "Add g [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.wl("pr")[1][-1], "w opened as a draft (dry-run)")
        self.assertEqual(
            self.wl("pr", "--apply"),
            (0, ["https://github.com/o/r/pull/6", "w opened as a draft"]),
        )
        self.assertIn("--draft", self.creates()[0].split())

    def test_ready_opens_a_workline_never_pushed_for_review(self):
        self.github_origin()
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        code, out = self.wl("ready")
        self.assertEqual(
            (code, out[-2:]), (0, ["w pushed (dry-run)", "w opened for review (dry-run)"])
        )
        self.assertFalse(self.git("ls-remote", "origin", "refs/heads/w"))
        code, out = self.wl("ready", "--apply", "--closes", "7")
        opened = ["w pushed", "https://github.com/o/r/pull/6", "w opened for review"]
        self.assertEqual((code, out[-3:]), (0, opened))
        self.assertNotIn("!PR", out)
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "w@{u}"), "origin/w")
        self.assertEqual(self.git("log", "--format=%s", "origin/main..origin/w"), "Say b [w]")
        self.assertNotIn("--draft", self.creates()[0].split())
        with open(os.path.join(self.dir, "bin", "calls")) as f:
            self.assertIn("--body - Say b [w]\nCloses #7\n", f.read())

    def test_ready_with_no_gh_says_the_push_opened_no_pull_request(self):
        self.github_origin()
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("ready", "--no-gh", "--apply"), (0, ["!PR", "w pushed"]))

    def test_ready_signs_a_workline_never_pushed_and_opens_it_for_review(self):
        self.commit("g", "g\n", "Add g [w]", "--no-gpg-sign")
        code, out = self.wl("ready", "--apply")
        opened = [
            "w signed",
            "w pushed",
            "https://github.com/o/r/pull/6",
            "w opened for review",
        ]
        self.assertEqual((code, out[1:]), (0, opened))
        self.assertEqual(self.git("log", "-1", "--format=%s %G?", "origin/w"), "Add g [w] G")

    def test_ready_opens_a_workline_already_pushed_for_review(self):
        self.commit("g", "g\n", "Add g [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.wl("ready"), (0, ["w opened for review (dry-run)"]))
        self.assertEqual(
            self.wl("ready", "--apply"),
            (0, ["https://github.com/o/r/pull/6", "w opened for review"]),
        )

    def open_pr(self, draft):
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([{"number": 5, "isDraft": draft, "isCrossRepository": False}], f)

    def test_ready_adds_closes_as_it_marks_ready(self):
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([{"number": 5, "url": "u", "isDraft": False}], f)
        self.commit("g", "g\n", "Add g [w]")
        self.git("push", "-q", "-u", "origin", "w")
        code, out = self.wl("ready", "--apply", "--closes", "7")
        self.assertEqual((code, out), (0, ["#5 u", "w ready"]))
        with open(os.path.join(self.dir, "bin", "calls")) as f:
            self.assertIn("pr edit 5 --body - Add g [w]\nCloses #7\n", f.read())

    def test_an_update_keeps_the_title(self):
        self.open_pr(False)
        self.commit("g", "g\n", "Add g [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.wl("pr", "--apply")[1][-1], "#5 updated")
        with open(os.path.join(self.dir, "bin", "calls")) as f:
            edit = next(c for c in f.read().splitlines() if c.startswith("pr edit"))
        self.assertNotIn("--title", edit.split())


class PrAs(SandboxCase):
    """pr proposes as GH_PR_USER, and says when gh will not return it to draft: gh knows the
    user t, pr create and edit print the token they ran with, and pr ready fails."""

    gh = """#!/bin/sh
case "$1 $2" in
"auth token") [ "$4" = t ] && echo token || exit 1 ;;
"pr list") echo "${PRS:-[]}" ;;
"pr create" | "pr edit") echo "$GH_TOKEN" ;;
"pr ready") exit 1 ;;
esac
"""

    def test_it_proposes_as_the_user_logged_in(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(
            self.wl("pr", "--apply", env={"GH_PR_USER": "u"}),
            (1, ["u not logged in, gh auth login"]),
        )
        self.assertEqual(
            self.wl("pr", "--apply", env={"GH_PR_USER": "t"}),
            (0, ["token", "w opened as a draft"]),
        )
        prs = json.dumps([{"number": 5, "isDraft": True, "isCrossRepository": False}])
        self.assertEqual(
            self.wl("pr", "--apply", env={"GH_PR_USER": "u", "PRS": prs}),
            (1, ["u not logged in, gh auth login"]),
        )

    def test_ready_opens_it_as_the_user_logged_in(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(
            self.wl("ready", "--apply", env={"GH_PR_USER": "u"}),
            (1, ["w pushed", "u not logged in, gh auth login"]),
        )
        self.assertEqual(
            self.wl("ready", "--apply", env={"GH_PR_USER": "t"}),
            (0, ["token", "w opened for review"]),
        )

    def test_a_draft_gh_will_not_return_says_so(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        prs = '[{"number": 5, "isDraft": false, "isCrossRepository": false}]'
        self.assertEqual(
            self.wl("pr", "--draft", "--apply", env={"PRS": prs}), (1, ["#5 not a draft"])
        )


class PrUpstream(SandboxCase):
    """pr under UPSTREAM=1 proposes from c's fork on its parent o/r."""

    gh = FORK_GH

    def setUp(self):
        super().setUp()
        self.fork(self.git("rev-parse", "origin/main"))
        with open(os.path.join(self.dir, "bin", "body"), "w") as f:
            f.write("Closes #3\n")
        self.commit("f", "b\n", "Say b [w]", "--no-gpg-sign")
        self.git("push", "-q", "-u", "origin", "w")

    def test_it_opens_an_unsigned_draft_from_the_fork_on_the_parent(self):
        self.assertEqual(self.wl("pr"), (1, ["w unsigned, sign it"]))
        self.assertEqual(
            self.wl("pr", "--upstream"), (0, ["- Say b [w]", "w opened as a draft (dry-run)"])
        )
        self.assertEqual(
            self.wl("pr", "--apply", env={"UPSTREAM": "1"}),
            (0, ["https://github.com/o/r/pull/6", "w opened as a draft"]),
        )
        self.assertIn(
            "o/r pr create --draft --base main --head c:w --title w --body - Say b [w]",
            self.calls(),
        )

    def test_push_needs_no_signature_from_the_fork(self):
        self.commit("f", "c\n", "Say c [w]", "--no-gpg-sign")
        self.assertEqual(self.wl("push"), (1, ["w unsigned, sign it"]))
        self.assertEqual(self.wl("push", "--upstream"), (0, ["w pushed"]))

    def test_it_refuses_while_origin_main_is_behind_the_parents(self):
        self.fork("1" * 40)
        self.assertEqual(
            self.wl("pr", "--upstream"), (1, ["origin/main behind o/r's main, up it"])
        )

    def test_it_updates_the_pull_request_of_the_fork_alone(self):
        prs = [
            {"number": n, "isDraft": False, "headRepositoryOwner": owner and {"login": owner}}
            for n, owner in ((6, None), (7, "x"), (8, "c"))
        ]
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump(prs, f)
        self.assertEqual(
            self.wl("pr", "--upstream", "--draft", "--apply"),
            (0, ["#8 updated, returned to draft"]),
        )
        self.assertIn("o/r pr edit 8 --body - Say b [w] Closes #3", self.calls())
        self.assertIn("o/r pr ready 8 --undo", self.calls())


class SilentGh(SandboxCase):
    """A gh that fails without a word still leaves a reason; pr edit fails too under
    EDIT_FAILS."""

    gh = """#!/bin/sh
case "$1 $2" in
"pr list") cat "$(dirname "$0")/prs" ;;
"pr create" | "pr ready") exit 1 ;;
"pr edit") [ -z "${EDIT_FAILS:-}" ] || exit 1 ;;
esac
"""

    def setUp(self):
        super().setUp()
        self.commit("g", "g\n", "Add g [w]")
        self.git("push", "-q", "-u", "origin", "w")

    def prs(self, *prs):
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump(prs, f)

    def test_pr_says_gh_failed(self):
        self.prs()
        self.assertEqual(self.wl("pr", "--apply"), (1, ["gh failed"]))
        self.prs({"number": 5, "isDraft": True, "isCrossRepository": False})
        self.assertEqual(self.wl("pr", "--apply", env={"EDIT_FAILS": "1"}), (1, ["gh failed"]))

    def test_ready_says_it_is_still_a_draft(self):
        self.prs({"number": 5, "url": "u", "isDraft": True, "isCrossRepository": False})
        self.assertEqual(self.wl("ready", "--apply"), (1, ["#5 u", "#5 still a draft"]))


class Checks(PullRequestCase):
    """checks reports PR review, staleness, closing issues, and check state in one gh call."""

    def checks(self, *args):
        code, out = self.wl("checks", *args)
        head = "#5 https://github.com/o/r/pull/5 "
        self.assertTrue(out[0].startswith(head), out)
        return code, out[0][len(head) :]

    def test_a_pull_request_just_changed_has_no_checks_yet(self):
        self.prs(updated=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        self.assertEqual(self.checks(), (0, "closes o/r#94, no checks yet"))
        self.prs()
        self.assertEqual(self.checks(), (0, "closes o/r#94, no checks"))

    def test_with_no_gh_or_no_pull_request_it_says_so(self):
        self.assertEqual(
            self.wl("checks", env={"GH": "0"}), (1, ["checks needs gh, drop GH=0"])
        )
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            f.write("[]")
        self.assertEqual(self.wl("checks"), (0, ["w has no open pull request"]))

    def test_a_reviewed_commit_origin_lacks_fails_to_fetch(self):
        self.prs(reviews=[review("r", "APPROVED", "0" * 40)])
        self.assertEqual(self.wl("checks"), (1, ["fetch failed"]))

    def test_a_check_counts_its_latest_run(self):
        self.prs(
            check_run("test", "CANCELLED"),
            check_run("test", started="2026-01-01T00:05:00Z"),
        )
        self.assertEqual(self.checks(), (0, "closes o/r#94, checks passed"))
        self.prs(check_run("test"), check_run("test", None, "QUEUED", None))
        self.assertEqual(self.checks(), (0, "closes o/r#94, checks running: test"))

    def test_the_pull_request_prints_from_one_gh_call(self):
        self.prs(check_run("test", "FAILURE"), reviews=[review("a", "APPROVED", self.tip)])
        self.assertEqual(
            self.wl("checks"),
            (
                1,
                [
                    (
                        "#5 https://github.com/o/r/pull/5 approved, closes o/r#94, "
                        "checks failed: test"
                    )
                ],
            ),
        )
        code, out = self.wl("checks", "--json")
        self.assertEqual(len(out), 1, out)
        self.assertEqual(
            (code, json.loads(out[0])),
            (
                1,
                {
                    "branch": "w",
                    "number": 5,
                    "url": "https://github.com/o/r/pull/5",
                    "draft": False,
                    "checks": {"state": "failed", "names": ["test"]},
                    "review": "approved",
                    "since": "unchanged",
                    "closes": ["o/r#94"],
                },
            ),
        )
        self.assertEqual(len([c for c in self.calls() if c.startswith("pr list")]), 2)

    def test_a_checkout_on_main_asks_gh_nothing(self):
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("checks"), (0, ["-"]))
        got = self.members("checks")
        self.assertEqual((got["branch"], got["number"]), ("main", None))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bin", "calls")))

    def test_a_gh_failure_prints_no_partial_json(self):
        self.assertEqual(self.wl("checks", "--json"), (1, ["gh failed"]))

    def test_the_review_is_githubs_or_each_reviewers_latest(self):
        self.prs(decision="REVIEW_REQUIRED")
        self.assertEqual(self.checks(), (0, "review required, closes o/r#94, no checks"))
        later = "2026-01-02T00:00:00Z"
        self.prs(
            reviews=[
                review("a", "CHANGES_REQUESTED", self.tip),
                review("a", "COMMENTED", self.tip, later),
                review("a", "APPROVED", self.tip, later),
                review("b", "APPROVED", self.tip),
            ]
        )
        self.assertEqual(self.checks(), (0, "approved, closes o/r#94, no checks"))
        self.prs(
            reviews=[
                review("a", "APPROVED", self.tip),
                review("b", "CHANGES_REQUESTED", self.tip),
            ]
        )
        self.assertEqual(self.checks(), (1, "changes requested, closes o/r#94, no checks"))
        code, out = self.wl("checks", "--json")
        self.assertEqual((code, json.loads(out[0])["review"]), (1, "changes requested"))
        self.prs(
            reviews=[
                review("a", "APPROVED", self.tip),
                review("a", "DISMISSED", self.tip, later),
            ]
        )
        self.assertEqual(self.checks(), (0, "closes o/r#94, no checks"))

    def test_a_rebase_keeps_the_review_and_a_change_makes_it_stale(self):
        self.prs(reviews=[review("a", "APPROVED", self.tip)])
        self.git("switch", "-q", "main")
        self.commit("g", "g\n", "Add g")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        self.git("rebase", "-q", "main")
        self.assertEqual(self.checks()[1], "approved, closes o/r#94, no checks")
        self.commit("f", "c\n", "Say c [w]")
        self.assertEqual(
            self.checks()[1], "approved, changed since review, closes o/r#94, no checks"
        )

    def test_a_reviewed_commit_a_rewrite_left_behind_is_fetched(self):
        self.git("config", "uploadpack.allowAnySHA1InWant", "true", cwd=self.origin)
        other = os.path.join(self.dir, "other")
        self.git("clone", "-q", "-b", "w", self.origin, other, cwd=self.dir)
        self.git("commit", "-q", "--amend", "-m", "Say b, reworded [w]", cwd=other)
        gone = self.git("rev-parse", "HEAD", cwd=other)
        self.git("push", "-q", "origin", "HEAD:refs/heads/gone", cwd=other)
        self.git("push", "-q", "origin", "--delete", "gone", cwd=other)
        self.prs(reviews=[review("a", "APPROVED", gone)])
        self.assertEqual(self.checks()[1], "approved, closes o/r#94, no checks")
        self.assertEqual(self.git("cat-file", "-t", gone), "commit")

    def test_wait_waits_until_they_finish(self):
        self.prs(check_run("test", None, "IN_PROGRESS"))
        self.prs(check_run("test", "FAILURE"), name="finished")
        self.assertEqual(self.checks(), (0, "closes o/r#94, checks running: test"))
        self.assertEqual(
            self.wl("checks", env={"WAIT": "1", "APPLY": "1"})[1][0].split(" ", 2)[2],
            "closes o/r#94, checks running: test",
        )
        self.assertEqual(self.checks("--wait"), (1, "closes o/r#94, checks failed: test"))
        self.assertIn("pr checks 5 --watch", self.calls())

    def test_wait_waits_between_watches_gh_sees_done(self):
        stuck = (
            check_run("test", None, "QUEUED"),
            check_run("test", started="2026-01-02T00:00:00Z"),
        )
        self.prs(*stuck)
        self.prs(*stuck, name="finished")
        with self.assertRaises(subprocess.TimeoutExpired):
            self.wl("checks", "--wait", timeout=1)
        self.assertEqual(self.calls().count("pr checks 5 --watch"), 1)

    def serve_next(self):
        """Make gh list bin/prs once, then bin/next."""
        gh = os.path.join(self.dir, "bin", "gh")
        with open(gh, "w") as f:
            f.write(
                "#!/bin/sh\n"
                'd=$(dirname "$0")\n'
                'echo "$*" >>"$d/calls"\n'
                'f="$d/prs"\n'
                '[ ! -f "$d/seen" ] || f="$d/next"\n'
                ': >"$d/seen"\n'
                "while [ $# -gt 0 ]; do case $1 in -q) q=$2 ;; esac; shift; done\n"
                'exec jq -r "$q" "$f"\n'
            )
        os.chmod(gh, 0o755)

    def test_wait_waits_for_the_pull_request_head_to_match_origin(self):
        old = self.git("rev-parse", "HEAD^")
        self.prs(check_run("test", "SUCCESS"), head=old)
        self.prs(check_run("test", "FAILURE"), name="next")
        self.serve_next()
        self.assertEqual(self.checks("--wait"), (1, "closes o/r#94, checks failed: test"))
        self.assertEqual(len(self.calls()), 2)

    def test_a_review_or_tip_sharing_no_history_with_main_is_changed_since(self):
        self.git("switch", "-q", "--orphan", "v")
        other = self.commit("g", "g\n", "Other [v]")
        for branch, oid in (("w", other), ("v", self.tip)):
            with self.subTest(branch):
                self.git("switch", "-q", branch)
                self.prs(check_run("test"), reviews=[review("m", "APPROVED", oid)])
                code, out = self.wl("checks")
                self.assertEqual((code, self.stderr), (0, ""))
                self.assertIn("changed since review", out[0])

    def test_wait_says_so_where_the_pull_request_is_gone(self):
        self.prs(check_run("test", "SUCCESS"), head=self.git("rev-parse", "HEAD^"))
        with open(os.path.join(self.dir, "bin", "next"), "w") as f:
            f.write("[]")
        self.serve_next()
        self.assertEqual(self.wl("checks", "--wait"), (1, ["w has no open pull request"]))

    def test_wait_watches_again_where_gh_saw_them_done_too_soon(self):
        running = check_run("test", None, "IN_PROGRESS")
        self.prs(running)
        self.prs(running, name="finished")
        self.prs(check_run("test"), name="later")
        self.assertEqual(self.checks("--wait"), (0, "closes o/r#94, checks passed"))
        self.assertEqual(self.calls().count("pr checks 5 --watch"), 2)

    def test_wait_fetches_when_origin_moved(self):
        other = self.other()
        with open(os.path.join(other, "g"), "w") as f:
            f.write("g\n")
        self.git("add", "g", cwd=other)
        self.git("commit", "-q", "-m", "Add g [w]", cwd=other)
        moved = self.git("rev-parse", "HEAD", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        self.prs(check_run("test", "SUCCESS"), head=moved)
        self.assertEqual(self.checks("--wait"), (0, "closes o/r#94, checks passed"))
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/w"), moved)


if __name__ == "__main__":
    unittest.main()
