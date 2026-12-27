import os
import shlex
import unittest

from tests.fixture import SandboxCase
from wl.commands import COMMANDS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Help(SandboxCase):
    """--help and help <command> print usage within 80 columns, never running the command, and
    a line wl cannot run says why."""

    def test_overview_lists_every_command_on_one_screen(self):
        code, out = self.wl("--help")
        self.assertEqual(code, 0)
        self.assertLessEqual(
            {*COMMANDS, "commit-msg", "completion"},
            {(line.split() or [""])[0] for line in out},
        )
        self.assertEqual(out[0], "usage: wl [-C <path>] <command> [options]")
        self.assertLessEqual(max(map(len, out[:-1])), 80)

    def test_overview_ends_with_the_line_that_updates_wl_from_home_as_tilde(self):
        for home, checkout in (
            (os.path.dirname(ROOT), f"~/{os.path.basename(ROOT)}"),
            (self.dir, shlex.quote(ROOT)),
        ):
            with self.subTest(home):
                out = self.wl("--help", env={"HOME": home})[1]
                self.assertEqual(out[-2:], ["To update wl, run:", f"# wl -C {checkout} up"])

    def test_command_help_lists_exactly_its_options(self):
        for name, handler in COMMANDS.items():
            code, out = self.wl(name, "--help")
            self.assertEqual((code, out[0].split()[:3]), (0, ["usage:", "wl", name]))
            listed = {line.split()[0] for line in out if line.startswith("  --")}
            self.assertEqual(listed, handler.OPTS, name)
            self.assertLessEqual(max(map(len, out)), 80)

    def test_help_never_runs_the_command(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push", "--help"), self.wl("help", "push"))
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/w"), "")

    def test_completion_help(self):
        code, out = self.wl("completion", "--help")
        self.assertEqual(code, 0)
        self.assertEqual((code, out), self.wl("help", "completion"))
        self.assertLessEqual(max(map(len, out)), 80)

    def test_unknown_command_fails(self):
        self.assertEqual(self.wl("bogus")[0], 2)
        self.assertEqual(self.wl("help", "bogus")[0], 2)

    def test_a_line_wl_cannot_run_says_why(self):
        for args, said in (
            ((), "usage:"),
            (("commit-msg",), "wl: commit-msg requires a file"),
            (("treeat", "--tip"), "wl: --tip needs a value"),
        ):
            with self.subTest(args):
                self.assertEqual(self.wl(*args), (2, []))
                self.assertTrue(self.stderr.startswith(said), self.stderr)
        gone = {"GIT_DIR": os.path.join(self.dir, "gone")}
        self.assertEqual(self.wl("status", env=gone), (1, ["not in a git checkout"]))

    def test_version(self):
        code, out = self.wl("--version")
        self.assertEqual((code, len(out)), (0, 1))
        self.assertTrue(out[0] == "wl" or out[0].startswith("wl "))
        self.assertFalse(out[0].endswith(" "))
        self.assertEqual(self.wl("--version", "extra")[0], 2)


if __name__ == "__main__":
    unittest.main()
