"""Tests for the help overview and the help of each command."""

import unittest

from tests.fixture import Workline
from wl.commands import COMMANDS


class Help(Workline):
    def test_overview_lists_every_command_on_one_screen(self):
        code, out = self.wl("--help")
        self.assertEqual(code, 0)
        self.assertLessEqual(
            {*COMMANDS, "commit-msg", "completion"},
            {(line.split() or [""])[0] for line in out},
        )
        self.assertLessEqual(max(map(len, out)), 80)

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

    def test_version(self):
        code, out = self.wl("--version")
        self.assertEqual((code, len(out)), (0, 1))
        self.assertRegex(out[0], r"^wl \d+\.\d+\.\d+")
        self.assertEqual(self.wl("--version", "extra")[0], 2)


if __name__ == "__main__":
    unittest.main()
