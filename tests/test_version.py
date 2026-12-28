"""A checkout reads `git describe` over its `v*` tags, the releases."""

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
        self.git("tag", "stray")

    def test_a_directory_without_a_release_tag_has_no_version(self):
        self.git("init", "-q")
        self.git("commit", "-q", "--allow-empty", "-m", "start")
        self.git("tag", "stray")
        self.assertEqual(version.read_version(self.dir), "")

    def test_a_stray_tag_is_not_named_and_an_annotated_release_is(self):
        self.tag()
        self.assertRegex(version.read_version(self.dir), r"^v1\.0\.0-1-g[0-9a-f]+$")

    def test_a_lightweight_release_is_named(self):
        self.tag()
        self.git("tag", "v1.1.0")
        self.assertEqual(version.read_version(self.dir), "v1.1.0")

    def test_the_callers_git_dir_is_not_read(self):
        self.tag()
        caller = {"GIT_DIR": os.path.join(ROOT, ".git"), "GIT_WORK_TREE": ROOT}
        with mock.patch.dict(os.environ, caller):
            self.assertRegex(version.read_version(self.dir), r"^v1\.0\.0-1-g[0-9a-f]+$")


if __name__ == "__main__":
    unittest.main()
