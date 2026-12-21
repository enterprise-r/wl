"""Tests for `wl completion bash` and the generated bash completion function."""

import os
import shlex
import subprocess
import unittest

from tests.fixture import BIN, Workline
from wl.commands import COMMANDS


class Completion(Workline):
    def _complete(self, *words, cwd=None):
        exe = os.environ.get("WL") or os.path.join(BIN, "wl")
        cword = len(words) - 1
        words_lit = " ".join(shlex.quote(w) for w in words)
        script = (
            f'eval "$({shlex.quote(exe)} completion bash)"\n'
            f"COMP_WORDS=({words_lit})\n"
            f"COMP_CWORD={cword}\n"
            "_wl\n"
            'if ((${#COMPREPLY[@]})); then printf "%s\\n" "${COMPREPLY[@]}"; fi\n'
        )
        p = subprocess.run(
            ["bash", "-c", script],
            cwd=cwd or self.repo,
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )
        return p.stdout.splitlines()

    def test_cli_validation_and_outside_git_repo(self):
        exe = os.environ.get("WL") or os.path.join(BIN, "wl")
        p = subprocess.run(
            [exe, "completion", "bash"],
            cwd=self.dir,
            env=self.env,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0)
        syntax = subprocess.run(
            ["bash", "-n"], input=p.stdout, check=False, capture_output=True, text=True
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)
        self.assertEqual(self.wl("completion")[0], 2)
        self.assertEqual(self.wl("completion", "zsh")[0], 2)
        self.assertEqual(self.wl("completion", "bash", "extra")[0], 2)

    def test_top_level_and_special_commands(self):
        self.assertEqual(
            set(self._complete("wl", "")),
            {*COMMANDS, "commit-msg", "completion", "help"},
        )
        self.assertEqual(self._complete("wl", "-"), ["--help", "--version", "-h"])
        self.assertEqual(
            set(self._complete("wl", "help", "")),
            {*COMMANDS, "commit-msg", "completion"},
        )
        self.assertEqual(self._complete("wl", "completion", ""), ["bash"])
        os.makedirs(os.path.join(self.repo, "sub dir"))
        with open(os.path.join(self.repo, "msg.txt"), "w") as f:
            f.write("hi\n")
        self.assertIn("msg.txt", self._complete("wl", "commit-msg", ""))

    def test_command_options_and_flag_values(self):
        for name, handler in COMMANDS.items():
            if hasattr(handler, "WORKLINE"):
                got = self._complete("wl", name, "-")
            else:
                got = self._complete("wl", name, "")
            self.assertEqual(set(got), handler.OPTS | {"-h", "--help"}, name)

        self.assertEqual(self._complete("wl", "rebase", "--onto", ""), ["main", "branch"])
        self.assertEqual(
            self._complete("wl", "status", "--field", ""),
            ["branch", "dirty", "line", "main", "pr"],
        )
        self.assertEqual(
            set(self._complete("wl", "status", "--field", "dirty", "-")),
            COMMANDS["status"].OPTS | {"-h", "--help"},
        )
        os.makedirs(os.path.join(self.repo, "sub dir"))
        self.assertEqual(self._complete("wl", "patch", "--prefix", "sub"), ["sub dir"])
        self.assertEqual(self._complete("wl", "pr", "--closes", ""), [])
        self.assertEqual(self._complete("wl", "treeat", "--tip", ""), [])

    def test_workline_branch_completion(self):
        self.git("push", "-q", "-u", "origin", "w")
        self.git("branch", "local-only", "origin/main")
        self.git("update-ref", "refs/remotes/origin/remote-only", "origin/main")
        self.git("update-ref", "refs/remotes/origin/archive/old", "origin/main")
        self.git("update-ref", "refs/remotes/origin/HEAD", "origin/main")

        self.assertEqual(
            self._complete("wl", "branch", ""),
            ["local-only", "main", "remote-only", "w"],
        )
        self.assertEqual(self._complete("wl", "up", ""), ["remote-only", "w"])
        self.assertEqual(
            self._complete("wl", "close", ""),
            ["local-only", "remote-only", "w"],
        )
        self.assertEqual(
            set(self._complete("wl", "up", "w", "")),
            COMMANDS["up"].OPTS | {"-h", "--help"},
        )
        self.assertEqual(self._complete("wl", "branch", "", cwd=self.dir), [])


if __name__ == "__main__":
    unittest.main()
