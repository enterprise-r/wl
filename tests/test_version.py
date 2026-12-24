"""A package sets VERSION. A checkout reads `git describe`: annotated tags only."""

import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from wl import version

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Version(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="wl-version-")
        self.addCleanup(shutil.rmtree, self.dir)
        self.calls = []
        real = version.subprocess.run

        def counting(args, *a, **k):
            if list(args[:1]) == ["git"] and "describe" in args:
                self.calls.append(list(args))
            return real(args, *a, **k)

        version.subprocess.run = counting
        self.addCleanup(setattr, version.subprocess, "run", real)

    def test_a_set_version_is_kept_and_git_is_not_read(self):
        with open(os.path.join(self.dir, "VERSION"), "w", encoding="utf-8") as f:
            f.write(" 1.2.3 \n")
        self.assertEqual(version.read_version(self.dir), "1.2.3")
        self.assertEqual(self.calls, [])

    def test_version_prints_a_set_version(self):
        wl = os.environ.get("WL") or os.path.join(ROOT, "bin", "wl")
        if os.path.commonpath([os.path.realpath(wl), ROOT]) != ROOT:
            self.skipTest("an installed wl reads the VERSION in its package")
        path = os.path.join(ROOT, "wl", "VERSION")
        with open(path, "x", encoding="utf-8") as f:
            f.write(" 9.9.9 \n")
        self.addCleanup(os.remove, path)
        got = subprocess.run([wl, "--version"], capture_output=True, text=True, check=False)
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, "wl 9.9.9\n", ""))

    def test_a_missing_version_file_reads_git_describe(self):
        self.assertEqual(version.read_version(self.dir), "")
        self.assertEqual(self.calls, [["git", "-C", self.dir, "describe"]])

    def test_an_empty_version_file_reads_git_describe(self):
        with open(os.path.join(self.dir, "VERSION"), "w", encoding="utf-8") as f:
            f.write(" \n")
        self.assertEqual(version.read_version(self.dir), "")
        self.assertEqual(self.calls, [["git", "-C", self.dir, "describe"]])

    def git(self, *args):
        subprocess.run(
            [
                "git",
                "-C",
                self.dir,
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@t",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "tag.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            check=True,
            capture_output=True,
        )

    def tag(self):
        self.git("init", "-q")
        self.git("commit", "-q", "--allow-empty", "-m", "start")
        self.git("tag", "-a", "v1.0.0", "-m", "1.0.0")
        self.git("commit", "-q", "--allow-empty", "-m", "day")
        self.git("tag", "light")

    def test_a_lightweight_tag_is_not_named_and_an_annotated_one_is(self):
        self.tag()
        self.assertRegex(version.read_version(self.dir), r"^v1\.0\.0-1-g[0-9a-f]+$")

    def test_the_callers_git_dir_is_not_read(self):
        self.tag()
        caller = {"GIT_DIR": os.path.join(ROOT, ".git"), "GIT_WORK_TREE": ROOT}
        with mock.patch.dict(os.environ, caller):
            self.assertRegex(version.read_version(self.dir), r"^v1\.0\.0-1-g[0-9a-f]+$")

    def test_version_file_is_not_in_the_index(self):
        got = subprocess.run(
            ["git", "-C", ROOT, "ls-files", "--", "wl/VERSION"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(got.stdout, "")
        self.assertFalse(os.path.exists(os.path.join(ROOT, "VERSION")))


if __name__ == "__main__":
    unittest.main()
