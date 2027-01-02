"""Tests for undo: putting back what the last command moved of a workline."""

import json
import os
import subprocess
import unittest

from tests.fixture import STEP_GH, SandboxCase


class Undo(SandboxCase):
    """undo puts back the tip, origin/<w> and the lease as the last command to move the tip or
    origin/<w> found them, and saves what it leaves, so that undo again redoes."""

    def refs(self):
        """(tip, origin/<w> on origin, lease) of w."""
        origin = self.git(
            "for-each-ref", "--format=%(objectname)", "refs/heads/w", cwd=self.origin
        )
        lease = self.git("for-each-ref", "--format=%(objectname)", "refs/wl/lease/w")
        return self.git("rev-parse", "w"), origin or None, lease or None

    def short(self, sha):
        return self.git("rev-parse", "--short", sha)

    def test_nothing_to_undo(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("undo"), (0, ["-"]))
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("undo"), (0, ["-"]))
        self.git("switch", "-q", "--detach")
        self.assertEqual(self.wl("undo"), (1, ["detached"]))

    def test_a_ready_folding_into_the_wrong_commit_is_undone_then_redone(self):
        lexer = self.commit("l", "l\n", "Add lexer [w]")
        parser = self.commit("p", "p\n", "Add parser [w]")
        fixup = self.commit("t", "t\n", "fixup", f"--fixup={lexer}")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        before = self.refs()
        self.assertEqual(self.wl("ready", "--no-gh", "--apply")[1][-1], "w pushed")
        folded = self.refs()
        self.assertEqual(folded[0], folded[1])
        out = [
            f"out {self.short(f'{folded[0]}~{n}')} Add {name} [w]"
            for n, name in ((1, "lexer"), (0, "parser"))
        ]
        back = [
            f"back {self.short(lexer)} Add lexer [w]",
            f"back {self.short(parser)} Add parser [w]",
            f"back {self.short(fixup)} fixup! Add lexer [w]",
        ]
        said = "w and origin/w back before ready, pull request unchanged"
        self.assertEqual(self.wl("undo"), (0, [*out, *back, f"{said} (dry-run)"]))
        self.assertEqual(self.refs(), folded)
        self.assertEqual(self.wl("undo", "--apply"), (0, [*out, *back, said]))
        self.assertEqual(self.refs(), before)

        code, out = self.wl("undo", "--apply")
        self.assertEqual((code, out[-1]), (0, "w and origin/w back before undo"))
        self.assertEqual(self.refs(), folded)

    def test_a_diverged_up_reset_is_undone_and_its_push_refused(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Other [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        local = self.commit("g", "c\n", "Say c [w]")
        before = self.refs()
        self.assertEqual(self.wl("up", "--apply")[1][-1], "w reset")
        code, out = self.wl("undo", "--apply")
        self.assertEqual(out[-2:], [f"back {self.short(local)} Say c [w]", "w back before up"])
        self.assertEqual((code, self.refs()), (0, before))
        code, out = self.wl("push", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("moved on origin since up")))
        self.assertEqual(self.wl("rebase", "--apply"), (0, ["w rebased onto origin/w"]))
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))

    def test_a_bad_update_taken_with_up_is_undone_and_replaced_with_git(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        before = self.refs()
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Bad [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        bad = self.git("rev-parse", "HEAD", cwd=other)
        self.assertEqual(self.wl("up")[1][-1], "w up")
        out = [f"out {self.short(bad)} Bad [w]", "w back before up"]
        self.assertEqual(self.wl("undo", "--apply"), (0, out))
        self.assertEqual(self.refs(), (before[0], bad, before[2]))
        self.commit("g", "c\n", "Mine [w]")
        code, out = self.wl("push", "--apply")
        self.assertEqual((code, out[-1]), (1, self.refused("moved on origin since up")))
        self.git(*out[-1].split(" or git ", 1)[1].split())
        self.assertEqual(self.refs()[:2], (self.git("rev-parse", "w"),) * 2)

    def test_an_up_of_main_is_undone_until_the_next_up(self):
        self.git("switch", "-q", "main")
        start = self.git("rev-parse", "main")
        other = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Breaking", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        breaking = self.git("rev-parse", "HEAD", cwd=other)
        self.assertEqual(self.wl("up")[1][-1], "main up")
        out = [f"out {self.short(breaking)} Breaking", "main back before up"]
        self.assertEqual(self.wl("undo", "--apply"), (0, out))
        self.assertEqual(self.git("rev-parse", "main"), start)
        self.assertEqual(self.wl("up")[1][-1], "main up")
        self.assertEqual(self.git("rev-parse", "main"), breaking)

    def test_a_rebase_onto_main_is_undone_for_one_onto_the_branch(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        main = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Main move", cwd=main)
        self.git("push", "-q", "origin", "main", cwd=main)
        self.assertEqual(self.wl("rebase", "--apply"), (0, ["w rebased onto origin/main"]))
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "w back before rebase")
        self.assertEqual(self.git("rev-parse", "w"), tip)
        self.assertEqual(self.wl("rebase", "--onto", "branch", "--apply"), (0, ["-"]))

    def test_a_rebase_handed_off_is_undone_after_a_bad_resolution(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        other = self.other()
        with open(os.path.join(other, "f"), "w") as f:
            f.write("theirs\n")
        self.git("commit", "-q", "-am", "Theirs [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        mine = self.commit("f", "mine\n", "Mine [w]")
        before = self.refs()
        self.assertEqual(self.wl("rebase", "--apply"), (1, ["w conflicts, rebase by hand"]))
        self.assertEqual(self.refs()[0], mine)
        self.assertEqual(self.wl("undo"), (0, ["-"]))
        self.git("fetch", "-q", "origin")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("rebase", "origin/w")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("wrong\n")
        self.git("add", "f")
        self.git("rebase", "--continue", env={"GIT_EDITOR": "true"})
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "w back before rebase")
        self.assertEqual(self.refs(), before)

    def test_a_ready_handed_off_is_undone(self):
        first = self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "Say c [w]")
        tip = self.commit("f", "d\n", "fixup", f"--fixup={first}")
        self.assertEqual(
            self.wl("ready", "--local", "--apply")[1][-1], "w conflicts, rebase by hand"
        )
        self.git("reset", "-q", "--hard", first)
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "w back before ready")
        self.assertEqual(self.git("rev-parse", "w"), tip)

    def test_a_sign_with_the_wrong_key_is_undone_to_sign_again(self):
        unsigned = self.commit("f", "b\n", "Unsigned [w]", "--no-gpg-sign")
        self.assertEqual(self.wl("sign", "--apply"), (0, ["w signed"]))
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "w back before sign")
        self.assertEqual(self.git("rev-parse", "w"), unsigned)
        self.assertEqual(self.wl("sign", "--apply"), (0, ["w signed"]))

    def test_a_push_is_undone_on_origin_alone_and_redone(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        before = self.refs()
        dump = self.commit("g", "debug\n", "Add debug dump [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        pushed = self.refs()
        out = f"origin out {self.short(dump)} Add debug dump [w]"
        self.assertEqual(self.wl("undo"), (0, [out, "origin/w back before push (dry-run)"]))
        self.assertEqual(self.wl("undo", "--apply"), (0, [out, "origin/w back before push"]))
        self.assertEqual(self.refs(), (dump, *before[1:]))
        back = f"origin back {self.short(dump)} Add debug dump [w]"
        self.assertEqual(self.wl("undo", "--apply"), (0, [back, "origin/w back before undo"]))
        self.assertEqual(self.refs(), pushed)

    def test_a_first_push_is_undone_by_deleting_origin_w(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        out = f"origin out {self.short(tip)} Say b [w]"
        self.assertEqual(self.wl("undo", "--apply"), (0, [out, "origin/w back before push"]))
        self.assertEqual(self.refs(), (tip, None, None))
        self.assertEqual(self.wl("status", "--local", "--field", "line"), (0, ["!PUSH"]))
        self.assertEqual(self.wl("up"), (0, ["no origin/w"]))
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "origin/w back before undo")
        self.assertEqual(self.refs(), (tip, tip, tip))
        self.assertEqual(self.wl("status", "--local", "--field", "line"), (0, []))

    def test_githubs_banner_on_putting_origin_w_back_is_said_as_pr(self):
        self.github_origin()
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["!PR", "w pushed"]))
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "origin/w back before push")
        self.assertEqual(
            self.wl("undo", "--apply")[1][-2:], ["!PR", "origin/w back before undo"]
        )
        self.assertEqual(self.stderr, "")

    def test_undo_refuses_once_origin_moved(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Other [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        moved = self.refs()
        self.assertEqual(self.wl("undo", "--apply"), (1, ["origin/w moved since push"]))
        self.assertEqual(self.refs(), moved)

    def test_undo_refuses_a_dirty_checkout_and_without_origin(self):
        self.commit("f", "b\n", "Say b [w]")
        self.commit("f", "c\n", "Say c [w]", "--no-gpg-sign")
        self.assertEqual(self.wl("sign", "--apply"), (0, ["w signed"]))
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "dirty")
        self.git("checkout", "-q", "f")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "gone"))
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "fetch failed")

    def test_close_drops_the_slot(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        self.assertEqual(self.wl("close", "--no-gh", "--apply")[1][-1], "w closed")
        self.assertEqual(self.git("for-each-ref", "refs/wl/"), "")

    def test_prune_of_current_branch_writes_no_slot(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("push", "-q", "origin", "w:refs/heads/main")
        self.assertEqual(self.wl("prune", "--no-gh", "--apply")[0], 0)
        self.assertEqual(self.wl("undo"), (0, ["-"]))

    def test_up_joining_and_leaving_save_the_moved_branch_slot(self):
        start_main = self.git("rev-parse", "main")
        first = self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        self.git("switch", "-q", "main")
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Other [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        self.assertEqual(self.wl("up", "w")[1][-1], "w joined")
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "w back before up")
        self.assertEqual(self.git("rev-parse", "w"), first)

        self.assertEqual(self.wl("up")[1][-1], "w up")
        self.git("push", "-q", "origin", "w:refs/heads/main")
        self.git("push", "-q", "origin", ":refs/heads/w")
        self.assertEqual(self.wl("up")[1][-1], "w on main")
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "main back before up")
        self.assertEqual(self.git("rev-parse", "main"), start_main)

    def test_slot_saves_without_identity_and_errors_pass_stderr_off_json(self):
        self.git("switch", "-q", "main")
        start = self.git("rev-parse", "main")
        other = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Main move", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        no_id = {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "HOME": os.path.join(self.dir, "empty"),
        }
        os.makedirs(no_id["HOME"], exist_ok=True)
        code, out = self.wl("up", "--json", env=no_id)
        self.assertEqual((code, len(out)), (0, 1))
        self.assertEqual(json.loads(out[0])["outcome"], "up")
        self.assertEqual(self.wl("undo", "--apply")[1][-1], "main back before up")
        self.assertEqual(self.git("rev-parse", "main"), start)

        os.makedirs(os.path.join(self.repo, ".git", "refs", "wl", "undo"), exist_ok=True)
        with open(os.path.join(self.repo, ".git", "refs", "wl", "undo", "main.lock"), "w"):
            pass
        code, out = self.wl("up", "--json")
        self.assertEqual((code, len(out)), (0, 1))
        self.assertEqual(json.loads(out[0])["outcome"], "up")
        self.assertIn("main undo not saved", self.stderr)
        self.assertIn("refs/wl/undo/main", self.stderr)

    def test_lease_restore_failure_passes_git_stderr(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Other [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        self.assertEqual(self.wl("up")[1][-1], "w up")
        with open(os.path.join(self.repo, ".git", "refs", "wl", "lease", "w.lock"), "w"):
            pass
        code, out = self.wl("undo", "--apply")
        self.assertEqual((code, out[-1]), (1, "lease of w not put back"))
        self.assertIn("refs/wl/lease/w", self.stderr)


class IndividualUndo(SandboxCase):
    """ready --individual ending back at origin/<w> leaves the previous undo slot intact."""

    gh = STEP_GH

    def test_no_op_individual_walk_does_not_overwrite_the_slot(self):
        self.commit("f", "b\n", "Say b [w]")
        self.commit("g", "c\n", "Say c [w]")
        self.assertEqual(self.wl("push"), (0, ["w pushed"]))
        with open(os.path.join(self.dir, "bin", "checked"), "w") as f:
            f.write(f"{self.git('rev-parse', 'w')}\n")
        self.assertEqual(self.wl("ready", "--individual", "--apply")[1][-1], "w ready")
        self.assertEqual(self.wl("undo")[1][-1], "origin/w back before push (dry-run)")


if __name__ == "__main__":
    unittest.main()
