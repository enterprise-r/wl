"""Tests for read-only inspection commands: status, dirty, ds, news, worklog, patch."""

import json
import os
import unittest

from tests.fixture import STATUS_GH, Workline


class Status(Workline):
    """status shows the checkout against origin/main, and its workline's open pull request."""

    gh = STATUS_GH

    def prs(self, *heads):
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump(
                [
                    {"headRefName": h, "number": n, "isCrossRepository": False}
                    for n, h in enumerate(heads, 5)
                ],
                f,
            )

    def test_main_counts_ahead_and_behind_origin_main(self):
        self.assertEqual(self.wl("status", "--field", "main"), (0, []))
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("status", "--field", "main"), (0, ["+1"]))
        self.git("switch", "-q", "main")
        self.commit("g", "g\n", "Add g")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        self.assertEqual(self.wl("status", "--field", "main"), (0, ["+1 -1"]))

    def test_pr_names_only_the_open_pull_request_of_the_workline(self):
        self.prs("v")
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["-"]))
        self.prs("v", "w")
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["origin#6"]))
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["-"]))
        self.git("switch", "-q", "--detach", "HEAD")
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["-"]))


class InspectJson(Workline):
    """--json prints one JSON member per line, null where the text prints -."""

    gh = STATUS_GH
    prs = Status.prs

    def test_status_json_includes_pr_and_skips_gh_with_no_gh(self):
        self.prs("v", "w")
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(
            self.members("status"),
            {
                "branch": "w",
                "dirty": 0,
                "line": None,
                "main": [1, 0],
                "pr": "origin#6",
            },
        )
        self.assertEqual(self.members("status", "--field", "pr"), {"pr": "origin#6"})
        os.remove(os.path.join(self.dir, "bin", "prs"))  # gh would fail if called
        self.assertEqual(self.members("status", "--no-gh")["pr"], None)
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(self.members("status", "--field", "line"), {"line": [0, 0]})
        self.assertEqual(self.wl("status", "--field", "files")[0], 2)

    def test_files_are_lettered_over_main_and_over_the_upstream(self):
        self.assertEqual(self.wl("files"), (0, ["-"]))
        self.assertEqual(self.members("files"), {"files": []})
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(
            self.members("files")["files"],
            [{"path": "f", "main": "M", "push": "M"}],
        )  # never pushed: all of it is to push
        self.assertEqual(self.wl("files"), (0, ["MM f"]))
        self.git("push", "-q", "-u", "origin", "w")
        self.git("mv", "f", "g")
        self.git("commit", "-q", "-m", "Move f [w]")
        self.commit("h h", "h\n", "Add h [w]")
        self.assertEqual(
            self.members("files")["files"],
            [
                {"path": "f", "main": "D", "push": None},
                {"path": "g", "main": "A", "push": "R"},
                {"path": "h h", "main": "A", "push": "A"},
            ],
        )
        self.assertEqual(self.wl("files"), (0, ["D- f", "AR g", "AA h h"]))

    def test_dirty_lists_each_file_with_its_code(self):
        self.assertEqual(self.members("dirty"), {"files": []})
        self.git("mv", "f", "g")
        os.makedirs(os.path.join(self.repo, "new"))
        for n in ("a", "b"):
            with open(os.path.join(self.repo, "new", n), "w") as f:
                f.write(n)
        self.assertEqual(
            self.members("dirty")["files"],
            [
                {"path": "g", "code": "R ", "from": "f"},
                {"path": "new/a", "code": "??"},
                {"path": "new/b", "code": "??"},
            ],
        )
        self.assertEqual(self.members("status", "--field", "dirty"), {"dirty": 3})

    def test_ds_counts_the_lines_each_file_adds_and_removes(self):
        self.commit("f", "b\nc\n", "Say b [w]")
        self.commit("bin", "\0\1", "Add bin [w]")
        self.assertEqual(
            self.members("ds")["files"],
            [
                {"path": "bin", "add": None, "del": None},
                {"path": "f", "add": 2, "del": 1},
            ],
        )
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.assertEqual(self.members("ds"), {"files": None})

    def test_worklog_lists_each_commits_files_and_trailers(self):
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("b\n")
        self.git(
            "commit", "-qam", "Say b [w]", "-m", "Rewrite: paths\nCo-authored-by: x <x@x>"
        )
        sha = self.git("rev-parse", "--short", "HEAD")
        self.git("mv", "f", "g g")
        self.git("commit", "-q", "--allow-empty", "-m", "Move f [w]")
        self.git("commit", "-q", "--allow-empty", "-m", "Nothing [w]")
        self.assertEqual(
            self.members("worklog")["commits"],
            [
                {
                    "sha": sha,
                    "subject": "Say b [w]",
                    "trailers": {"Rewrite": ["paths"], "Co-authored-by": ["x <x@x>"]},
                    "files": ["f"],
                },
                {
                    "sha": self.git("rev-parse", "--short", "HEAD~"),
                    "subject": "Move f [w]",
                    "trailers": {},
                    "files": ["f", "g g"],
                },
                {
                    "sha": self.git("rev-parse", "--short", "HEAD"),
                    "subject": "Nothing [w]",
                    "trailers": {},
                    "files": [],
                },
            ],
        )

    def test_patch_is_the_workline_from_its_base_to_the_working_tree(self):
        base = self.git("rev-parse", "HEAD")
        self.commit("f", "b\n", "Say b [w]")
        self.git("mv", "f", "g")
        with open(os.path.join(self.repo, "new"), "w") as f:
            f.write("untracked\n")
        got = self.members("patch", "--prefix", "sub/")
        self.assertEqual(got["base"], base)
        self.assertEqual(
            [
                line
                for line in got["patch"].splitlines()
                if line.startswith(("diff", "-", "+"))
            ],
            [
                "diff --git a/sub/f b/sub/f",
                "--- a/sub/f",
                "+++ /dev/null",
                "-a",
                "diff --git a/sub/g b/sub/g",
                "--- /dev/null",
                "+++ b/sub/g",
                "+b",
            ],
        )
        self.assertEqual(self.wl("patch", "--prefix", ".")[1][0], "diff --git a/f b/f")
        self.git("reset", "-q", "--hard", base)
        self.assertEqual(self.members("patch"), {"base": base, "patch": None})
        self.assertEqual(self.wl("patch"), (0, ["-"]))
        self.git("switch", "-q", "main")
        self.assertEqual(self.members("patch"), {"base": None, "patch": None})
        self.assertEqual(self.wl("patch"), (0, ["-"]))

    def test_news_and_worklog_list_commits_by_branch(self):
        self.assertEqual(self.members("worklog"), {"branch": "w", "commits": []})
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.members("worklog")["commits"][0]["subject"], "Say b [w]")
        self.assertEqual([c["subject"] for c in self.members("news")["commits"]], ["Start"])
        self.git("switch", "-q", "main")
        self.assertEqual(self.members("worklog"), {"branch": "main", "commits": []})


if __name__ == "__main__":
    unittest.main()
