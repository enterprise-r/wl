import os
import unittest

from tests.fixture import SandboxCase


class Dir(SandboxCase):
    """wl -C <path> runs as if started in <path>, each -C from the one before, ahead of the
    command alone."""

    def test_runs_in_the_checkout_it_names_from_anywhere_within(self):
        here = self.wl("status")
        sub = os.path.join(self.repo, "sub")
        os.makedirs(sub)
        self.assertEqual(self.wl("-C", self.repo, "status", cwd=self.dir), here)
        self.assertEqual(self.wl("-C", "repo", "-C", "sub", "status", cwd=self.dir), here)
        self.assertEqual(self.wl("-C", self.dir, "status"), (1, ["not in a git checkout"]))

    def test_holds_for_help_version_completion_and_commit_msg(self):
        for args in (("--help",), ("help", "up"), ("--version",), ("completion", "bash")):
            with self.subTest(args):
                self.assertEqual(self.wl("-C", self.dir, *args), self.wl(*args))
        with open(os.path.join(self.repo, "msg"), "w") as f:
            f.write("Say b\n")
        self.assertEqual(self.wl("-C", "repo", "commit-msg", "msg", cwd=self.dir), (0, []))
        with open(os.path.join(self.repo, "msg")) as f:
            self.assertEqual(f.read(), "Say b [w]\n")

    def test_a_line_wl_cannot_run_says_why(self):
        for args, code, said in (
            (("-C",), 2, "wl: -C needs a path\n"),
            (("-C", "", "status"), 2, "wl: -C needs a path\n"),
            (("-C", self.dir, "-C"), 2, "wl: -C needs a path\n"),
            (("-C", self.dir), 2, "usage: wl [-C <path>] <command> [options]\n"),
            (
                ("-C", "gone", "status"),
                1,
                "wl: cannot change to gone: No such file or directory\n",
            ),
            (("-C", "f", "status"), 1, "wl: cannot change to f: Not a directory\n"),
            (("status", "-C", self.repo), 2, "wl: unexpected -C, see wl status --help\n"),
        ):
            with self.subTest(args):
                self.assertEqual(self.wl(*args), (code, []))
                self.assertTrue(self.stderr.startswith(said), self.stderr)


if __name__ == "__main__":
    unittest.main()
