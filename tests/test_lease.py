"""Tests for the lease a rewrite is pushed over."""

import os
import subprocess
import unittest

from tests.fixture import SandboxCase


class Lease(SandboxCase):
    """A rewrite goes to origin only over the lease, origin/<w> as a step last took it: each
    step that takes origin/<w> saves it, and none saves one it did not take."""

    def test_branch_saves_the_lease_of_the_origin_branch_it_tracks(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("switch", "-q", "main")
        self.git("branch", "-q", "-D", "w")
        self.assertEqual(self.wl("branch", "w"), (0, ["w"]))
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), tip)

    def test_push_lists_a_rewrite_then_pushes_it_over_the_lease(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), first)
        self.git("commit", "-q", "--amend", "-m", "Say b2 [w]")
        rewritten = self.git("rev-parse", "HEAD")
        self.assertEqual(
            self.wl("push"),
            (1, ["origin Say b [w]", "local Say b2 [w]", "w pushed (dry-run)"]),
        )
        self.assertEqual(self.git("rev-parse", "origin/w"), first)
        self.assertEqual(self.wl("push", "--apply"), (0, ["w pushed"]))
        self.assertEqual(self.git("rev-parse", "origin/w"), rewritten)
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), rewritten)

    def test_push_with_nothing_to_push_saves_the_lease(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.wl("push"), (0, ["-"]))
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), first)

    def test_a_push_git_cannot_track_saves_the_lease_and_fails(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        env = self.failing_git("branch --quiet")
        self.assertEqual(self.wl("push", env=env), (1, ["w pushed, not tracked"]))
        self.assertEqual(self.stderr, "fatal: injected\n")
        self.assertEqual(self.git("rev-parse", "origin/w", "refs/wl/lease/w"), f"{tip}\n{tip}")

    def test_push_refuses_a_rewrite_with_no_lease_or_when_origin_moved(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("commit", "-q", "--amend", "-m", "Say b2 [w]")
        for args in ((), ("--apply",)):
            code, out = self.wl("push", *args)
            self.assertEqual((code, out[-1]), (1, self.refused("never up")))
        self.git("update-ref", "refs/wl/lease/w", first)
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Other [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        code, out = self.wl("push", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("moved on origin since up")))
        self.assertRegex(out[-2], r"^origin [0-9a-f]+ Other \[w\]$")

    def test_the_forced_push_a_refusal_names_replaces_only_the_origin_commits_listed(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Bad [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        self.git("fetch", "-q", "origin")
        self.git("commit", "-q", "--amend", "-m", "Say b2 [w]")
        code, out = self.wl("push", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("moved on origin since up")))
        force = out[-1].split(" or git ", 1)[1].split()
        self.git("commit", "-q", "--allow-empty", "-m", "Later [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        with self.assertRaises(subprocess.CalledProcessError):
            self.git(*force)
        self.git("fetch", "-q", "origin")
        code, out = self.wl("push", "--apply")
        self.git(*out[-1].split(" or git ", 1)[1].split())
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "w"))

    def test_push_refused_over_a_moved_origin_goes_through_once_rebased(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Other [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        self.git("fetch", "-q", "origin")
        self.commit("g", "c\n", "Say c [w]")
        code, out = self.wl("push")
        self.assertEqual((code, out[-1]), (1, self.refused("moved on origin since up")))
        self.assertEqual(self.wl("rebase", "--local", "--apply")[0], 0)
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        self.assertEqual(self.git("log", "-1", "--format=%s", "origin/w~1"), "Other [w]")

    def test_rebase_onto_main_saves_the_lease_with_nothing_to_take_from_origin(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("switch", "-q", "main")
        self.commit("g", "g\n", "Main move")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        self.assertEqual(self.wl("rebase", "--apply"), (0, ["w rebased onto origin/main"]))
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), tip)

    def test_sign_saves_the_lease_before_it_rewrites(self):
        tip = self.commit("f", "b\n", "Unsigned [w]", "--no-gpg-sign")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.wl("sign", "--apply"), (0, ["w signed"]))
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), tip)

    def test_a_local_ready_saves_the_lease_it_took_and_never_forges_one(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.assertEqual(self.wl("ready", "--local", "--apply")[1][-1], "w folded")
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), first)
        self.assertEqual(
            self.wl("push"),
            (1, ["origin Say b [w]", "local Say b [w]", "w pushed (dry-run)"]),
        )
        self.assertEqual(self.wl("push", "--apply"), (0, ["w pushed"]))
        folded = self.git("rev-parse", "HEAD")
        self.assertEqual(self.git("rev-parse", "origin/w"), folded)
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), folded)

        # When HEAD does not contain origin/w, a local fold must not forge a lease over it.
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Other [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        self.git("fetch", "-q", "origin")
        self.commit("f", "d\n", "fixup", f"--fixup={folded}")
        self.assertEqual(self.wl("ready", "--local", "--apply")[1][-1], "w folded")
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), folded)
        code, out = self.wl("push", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("moved on origin since up")))

    def test_ready_saves_the_lease_before_it_folds_so_a_failed_push_can_be_retried(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "-u", "origin", "w")
        pushed = self.git("rev-parse", "origin/w")
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write("#!/bin/sh\necho not today >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        self.assertEqual(self.wl("ready", "--apply")[0], 1)
        self.assertEqual(self.git("rev-parse", "refs/wl/lease/w"), pushed)
        os.remove(hook)
        self.assertEqual(self.wl("push", "--apply"), (0, ["w pushed"]))
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))


if __name__ == "__main__":
    unittest.main()
