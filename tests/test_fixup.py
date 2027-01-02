import os
import unittest

from tests.fixture import SandboxCase


class Moves(SandboxCase):
    """fixup, amend and squash commit what ready folds into a commit over origin/main."""

    def setUp(self):
        super().setUp()
        self.b = self.commit("f", "b\n", "Say b [w]")

    def stage(self, text="c\n"):
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write(text)
        self.git("add", "f")

    def head(self):
        return self.git("log", "-1", "--format=%h %s")

    def test_each_commits_its_fold_of_the_one_commit(self):
        for move, subject in (
            ("fixup", "fixup! Say b [w]"),
            ("squash", "squash! Say b [w]"),
            ("amend", "amend! Say b [w]"),
        ):
            with self.subTest(move):
                self.stage(move)
                self.assertEqual(self.wl(move), (0, [self.head()]))
                self.assertEqual(self.head().split(" ", 1)[1], subject)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_amend_rewords_when_nothing_is_staged(self):
        self.assertEqual(self.wl("amend"), (0, [self.head()]))
        self.assertEqual(self.git("diff", "HEAD^", "HEAD"), "")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "amend! Say b [w]")

    def test_fixup_and_squash_need_staged_changes(self):
        for move in ("fixup", "squash"):
            self.assertEqual(self.wl(move), (1, ["nothing staged"]))
        self.assertEqual(self.git("rev-parse", "HEAD"), self.b)

    def test_before_the_first_commit_there_is_no_head(self):
        self.git("switch", "-q", "--orphan", "v")
        self.assertEqual(self.wl("amend"), (1, ["no HEAD"]))

    def test_several_commits_are_listed_without_their_folds(self):
        c = self.commit("g", "g\n", "Add g [w]")
        self.stage()
        self.wl("fixup", c)
        self.stage("d\n")
        tip = self.git("rev-parse", "HEAD")
        short = self.git("log", "--reverse", "--format=%h  # %s", "origin/main..HEAD~")
        self.assertEqual(self.wl("fixup"), (1, short.splitlines()))
        self.assertEqual(self.git("rev-parse", "HEAD"), tip)

    def test_target_by_prefix_of_any_case_or_a_line_of_the_list(self):
        self.commit("g", "g\n", "Add g [w]")
        line = self.git("log", "-1", "--format=%h  # %s", self.b)
        for i, args in enumerate(([self.b[:7]], [self.b[:7].upper()], [line], line.split())):
            with self.subTest(args):
                self.stage(f"{i}\n")
                self.assertEqual(self.wl("fixup", *args)[0], 0)
                self.assertEqual(self.git("log", "-1", "--format=%s"), "fixup! Say b [w]")

    def test_words_after_the_target_are_not_read(self):
        self.commit("g", "g\n", "Drop --force from g [w]")
        line = self.git("log", "-1", "--format=%h  # %s")
        self.stage()
        self.assertEqual(self.wl("fixup", *line.split(), "-h")[0], 0)
        self.assertEqual(
            self.git("log", "-1", "--format=%s"), "fixup! Drop --force from g [w]"
        )

    def test_a_later_commit_of_a_repeated_subject_is_refused(self):
        self.commit("g", "g\n", "Add g [w]")
        later = self.commit("f", "c\n", "Say b [w]")
        short = self.git("rev-parse", "--short", self.b)
        self.stage("d\n")
        firsts = self.git("log", "--reverse", "--format=%h  # %s", "origin/main..HEAD~")
        self.assertEqual(self.wl("fixup"), (1, firsts.splitlines()))
        self.assertEqual(
            self.wl("fixup", later[:7]),
            (1, [f"{later[:7]} shares its subject with earlier {short}"]),
        )
        self.assertEqual(self.git("rev-parse", "HEAD"), later)
        self.assertEqual(self.wl("fixup", self.b[:7])[0], 0)

    def test_targets_off_the_workline_or_folds_are_refused(self):
        self.stage()
        self.wl("fixup")
        fold = self.git("rev-parse", "--short", "HEAD")
        start = self.git("rev-parse", "--short", "origin/main")
        self.stage("d\n")
        self.assertEqual(self.wl("fixup", fold), (1, [f"{fold} folds into another commit"]))
        self.assertEqual(self.wl("fixup", start), (1, [f"{start} not in origin/main..w"]))
        self.assertEqual(self.wl("fixup", "zz"), (1, ["zz not in origin/main..w"]))

    def test_an_ambiguous_prefix_lists_its_commits(self):
        for i in range(16):
            self.commit("g", f"{i}\n", f"Say {i} [w]")
        log = self.git(
            "log", "--reverse", "--format=%h  # %s", "origin/main..HEAD"
        ).splitlines()
        first = [line[0] for line in log]
        lead = next(c for c in first if first.count(c) > 1)
        self.stage()
        self.assertEqual(
            self.wl("fixup", lead),
            (1, [line for line in log if line[0] == lead] + [f"{lead} ambiguous"]),
        )

    def test_off_a_workline_nothing_is_committed(self):
        self.git("switch", "-q", "--detach")
        self.assertEqual(self.wl("fixup"), (1, ["detached"]))
        self.git("switch", "-q", "-c", "v", "origin/main")
        self.assertEqual(self.wl("amend"), (1, ["v has no commits to target"]))
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("amend"), (1, ["on main"]))
        self.assertEqual(self.git("rev-parse", "main"), self.git("rev-parse", "origin/main"))

    def test_a_failing_hook_is_said(self):
        self.stage()
        self.assertEqual(
            self.wl("fixup", env=self.failing_hook("pre-commit")), (1, ["not committed"])
        )
        self.assertEqual(self.git("rev-parse", "HEAD"), self.b)

    def test_ready_folds_them(self):
        self.stage()
        self.wl("fixup")
        self.wl("amend")
        self.assertEqual(self.wl("ready", "--local", "--apply")[1][-1], "w folded")
        self.assertEqual(self.git("log", "--format=%s", "origin/main..HEAD"), "Say b [w]")
        self.assertEqual(self.git("show", "HEAD:f"), "c")


if __name__ == "__main__":
    unittest.main()
