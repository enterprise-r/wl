"""Tests for read-only inspection commands."""

import json
import os
import platform
import shutil
import subprocess
import sys
import unittest

from tests.fixture import STATUS_GH, WL, SandboxCase


class Status(SandboxCase):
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

    def test_line_distinguishes_unpushed_gone_and_detached(self):
        self.assertEqual(self.wl("status", "--field", "line"), (0, ["!PUSH"]))
        self.assertEqual(self.members("status", "--field", "line"), {"line": "unpushed"})
        self.git("push", "-q", "-u", "origin", "w")
        self.git("push", "-q", "origin", "--delete", "w")
        self.assertEqual(self.wl("status", "--field", "line"), (0, ["!GONE"]))
        self.assertEqual(self.members("status", "--field", "line"), {"line": "gone"})
        self.assertIn("line !GONE", self.wl("status")[1])
        self.git("switch", "-q", "--detach", "HEAD")
        self.assertEqual(self.wl("status", "--field", "line"), (0, ["!HEAD"]))
        self.assertEqual(self.members("status", "--field", "line"), {"line": None})

    def test_pr_names_only_the_open_pull_request_of_the_workline(self):
        self.prs("v")
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["!PR"]))
        self.assertEqual(self.members("status", "--field", "pr"), {"pr": None})
        self.assertIn("pr !PR", self.wl("status")[1])
        self.prs("v", "w")
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["origin#6"]))
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["-"]))
        self.git("switch", "-q", "--detach", "HEAD")
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["-"]))

    def test_pr_adds_draft_and_review_when_there_is_one_to_act_on(self):
        bare = {"headRefName": "w", "number": 5, "isCrossRepository": False}
        review = {
            "author": {"login": "a"},
            "state": "APPROVED",
            "submittedAt": "2026-01-01T00:00:00Z",
        }
        changes = "changes requested"
        cases = (
            ({}, "origin#5", False, None),
            ({"isDraft": True}, "origin#5 draft", True, None),
            ({"reviewDecision": "APPROVED"}, "origin#5 approved", False, "approved"),
            ({"reviewDecision": "CHANGES_REQUESTED"}, f"origin#5 {changes}", False, changes),
            (
                {"isDraft": True, "reviewDecision": "APPROVED"},
                "origin#5 draft approved",
                True,
                "approved",
            ),
            (
                {"isDraft": True, "reviewDecision": "CHANGES_REQUESTED"},
                f"origin#5 draft {changes}",
                True,
                changes,
            ),
            ({"reviewDecision": "REVIEW_REQUIRED"}, "origin#5", False, None),
            (
                {"isDraft": True, "reviewDecision": "REVIEW_REQUIRED"},
                "origin#5 draft",
                True,
                None,
            ),
            ({"reviews": [review]}, "origin#5 approved", False, "approved"),
        )
        for extra, line, draft, decision in cases:
            with self.subTest(line=line):
                with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
                    json.dump([{**bare, **extra}], f)
                self.assertEqual(self.wl("status", "--field", "pr"), (0, [line]))
                self.assertEqual(
                    self.members("status", "--field", "pr"),
                    {"pr": {"name": "origin#5", "draft": draft, "review": decision}},
                )
                self.assertIn(f"pr {line}", self.wl("status")[1])


class GhRepo(SandboxCase):
    """gh runs on origin, as its URL names it, whatever its default repository: the stub records
    the GH_REPO of each call."""

    gh = '#!/bin/sh\necho "$GH_REPO" >>"$(dirname "$0")/repos"\necho "[]"\n'

    def test_gh_runs_on_origin(self):
        self.assertEqual(self.wl("status", env={"GH_REPO": "o/parent"})[0], 0)
        with open(os.path.join(self.dir, "bin", "repos")) as f:
            self.assertEqual(f.read().split(), [f"{os.path.basename(self.dir)}/origin"])


class InspectText(SandboxCase):
    """Without --json, the inspect steps print git's own short forms."""

    def test_each_step_prints_its_lines(self):
        start = self.git("log", "-1", "--format=%h %s", "main")
        self.commit("f", "b\n", "Say b [w]")
        said = self.git("log", "-1", "--format=%h %s")
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("g\n")
        for step, out in (
            ("dirty", ["?? g"]),
            ("ds", ["f | 2 +-", " 1 file changed, 1 insertion(+), 1 deletion(-)"]),
            ("worklog", [said]),
            ("news", [start]),
        ):
            with self.subTest(step):
                self.assertEqual(self.wl(step), (0, out))


class InspectJson(SandboxCase):
    """--json prints one JSON object, null where the text prints -."""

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
                "line": "unpushed",
                "main": [1, 0],
                "pr": {"name": "origin#6", "draft": False, "review": None},
            },
        )
        self.assertEqual(
            self.members("status", "--field", "pr"),
            {"pr": {"name": "origin#6", "draft": False, "review": None}},
        )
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
        with open(os.path.join(self.repo, "f"), "a") as f:
            f.write("d\n")
        self.assertEqual(
            self.members("ds", "--worktree")["files"],
            [
                {"path": "bin", "add": None, "del": None},
                {"path": "f", "add": 3, "del": 1},
            ],
        )
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.assertEqual(self.members("ds"), {"files": None})

    def test_worklog_lists_each_commits_files_and_trailers(self):
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("b\n")
        self.git(
            "commit",
            "-qam",
            "Say b [w #12]",
            "-m",
            "Mechanical: paths\nCo-authored-by: x <x@x>",
        )
        sha = self.git("rev-parse", "--short", "HEAD")
        self.git("mv", "f", "g g")
        self.git("commit", "-q", "--allow-empty", "-m", "fixup! Move f [fix #3]")
        self.git("commit", "-q", "--allow-empty", "-m", "Nothing [bonus]")
        self.assertEqual(
            self.members("worklog")["commits"],
            [
                {
                    "sha": sha,
                    "subject": "Say b",
                    "fixup": None,
                    "tag": "w",
                    "issues": ["#12"],
                    "workline": "w",
                    "mechanical": True,
                    "trailers": {"Mechanical": ["paths"], "Co-authored-by": ["x <x@x>"]},
                    "files": ["f"],
                },
                {
                    "sha": self.git("rev-parse", "--short", "HEAD~"),
                    "subject": "Move f",
                    "fixup": "fixup!",
                    "tag": "fix",
                    "issues": ["#3"],
                    "workline": None,
                    "mechanical": False,
                    "trailers": {},
                    "files": ["f", "g g"],
                },
                {
                    "sha": self.git("rev-parse", "--short", "HEAD"),
                    "subject": "Nothing",
                    "fixup": None,
                    "tag": "bonus",
                    "issues": [],
                    "workline": None,
                    "mechanical": False,
                    "trailers": {},
                    "files": [],
                },
            ],
        )

    def test_history_lists_every_commit_newest_first_with_time_files_and_facts(self):
        self.commit("f", "b\n", "Say b [w #7]")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("c\n")
        self.git("commit", "-qam", "Wrap [fix]\n\nMechanical: prettier")
        head = self.git("rev-parse", "--short", "HEAD")
        prev = self.git("rev-parse", "--short", "HEAD~")
        start = self.git("rev-parse", "--short", "HEAD~2")
        commits = self.members("history")["commits"]
        self.assertEqual([c["sha"] for c in commits], [head, prev, start])
        self.assertTrue(all(isinstance(c["time"], int) for c in commits))
        self.assertEqual(
            [{k: c[k] for k in c if k != "time"} for c in commits],
            [
                {
                    "sha": head,
                    "subject": "Wrap",
                    "fixup": None,
                    "tag": "fix",
                    "issues": [],
                    "workline": None,
                    "mechanical": True,
                    "files": ["f"],
                },
                {
                    "sha": prev,
                    "subject": "Say b",
                    "fixup": None,
                    "tag": "w",
                    "issues": ["#7"],
                    "workline": "w",
                    "mechanical": False,
                    "files": ["f"],
                },
                {
                    "sha": start,
                    "subject": "Start",
                    "fixup": None,
                    "tag": None,
                    "issues": [],
                    "workline": None,
                    "mechanical": False,
                    "files": ["f"],
                },
            ],
        )
        self.assertEqual(
            self.wl("history"),
            (0, [f"{head} Wrap [fix]", f"{prev} Say b [w #7]", f"{start} Start"]),
        )

    def test_history_on_an_unborn_repo_is_empty(self):
        empty = os.path.join(self.dir, "empty")
        os.makedirs(empty)
        self.git("init", "-q", "-b", "main", cwd=empty)
        self.repo = empty
        self.assertEqual(self.wl("history"), (0, ["-"]))
        self.assertEqual(self.members("history"), {"commits": []})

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
        self.assertEqual(self.wl("patch"), (0, []))
        self.git("switch", "-q", "main")
        self.assertEqual(self.members("patch"), {"base": None, "patch": None})
        self.assertEqual(self.wl("patch"), (0, []))

    def test_patch_keeps_the_bytes_git_apply_needs(self):
        with open(os.path.join(self.repo, "f"), "wb") as f:
            f.write(b"a\r\n\xe9\n")
        patch = subprocess.run(
            [WL, "patch"], cwd=self.repo, env=self.env, check=True, capture_output=True
        ).stdout
        subprocess.run(
            ["git", "apply", "-R", "--check"],
            cwd=self.repo,
            env=self.env,
            input=patch,
            check=True,
        )

    def test_news_and_worklog_list_commits_by_branch(self):
        base = self.git("rev-parse", "HEAD")
        self.assertEqual(self.members("worklog"), {"branch": "w", "base": base, "commits": []})
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.members("worklog")["commits"][0]["subject"], "Say b")
        self.assertEqual(self.members("worklog")["commits"][0]["tag"], "w")
        self.assertEqual([c["subject"] for c in self.members("news")["commits"]], ["Start"])
        self.git("switch", "-q", "main")
        self.assertEqual(
            self.members("worklog"), {"branch": "main", "base": None, "commits": []}
        )
        self.git("switch", "-q", "--detach", "w")
        got = self.members("worklog")
        self.assertEqual((got["branch"], got["base"]), (None, None))
        self.assertEqual([c["subject"] for c in got["commits"]], ["Say b"])

    def test_a_workline_with_no_merge_base_says_so(self):
        self.git("switch", "-q", "--orphan", "v")
        self.git("commit", "-q", "--allow-empty", "-m", "Other [v]")
        for mode in ([], ["--json"]):
            for args in (["worklog"], ["files"], ["ds"], ["ds", "--worktree"]):
                self.assertEqual(self.wl(*args, *mode), (1, ["no merge base"]), args)
                self.assertEqual(self.stderr, "")
            self.assertEqual(self.wl("patch", "--prefix", "sub", *mode), (1, []))
            self.assertEqual(self.stderr, "sub: no merge base\n")

    def test_files_with_no_merge_base_with_the_upstream_says_so(self):
        self.git("switch", "-q", "--orphan", "v")
        self.git("commit", "-q", "--allow-empty", "-m", "Other [v]")
        self.git("push", "-q", "origin", "v")
        self.git("switch", "-q", "w")
        self.git("branch", "-q", "-u", "origin/v")
        for mode in ([], ["--json"]):
            self.assertEqual(self.wl("files", *mode), (1, ["no merge base"]))
            self.assertEqual(self.stderr, "")

    def test_before_the_first_commit_each_says_what_it_lacks(self):
        self.git("switch", "-q", "--orphan", "v")
        for mode in ([], ["--json"]):
            for args in (["files"], ["ds"], ["ds", "--worktree"]):
                self.assertEqual(self.wl(*args, *mode), (1, ["no merge base"]), args)
                self.assertEqual(self.stderr, "")
        self.assertEqual(self.wl("sign", "--local"), (0, ["-"]))
        self.assertEqual(self.wl("status", "--field", "main"), (0, ["no HEAD"]))
        self.assertEqual(self.members("status", "--field", "main"), {"main": None})

    def test_patch_with_no_origin_main_fails_on_stderr(self):
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        for mode in ([], ["--json"]):
            self.assertEqual(self.wl("patch", "--prefix", "sub", *mode), (1, []))
            self.assertEqual(self.stderr, "sub: no origin/main\n")


class Env(SandboxCase):
    """env prints wl's tool versions and set modes, touching no repository or network."""

    gh = (
        "#!/bin/sh\n"
        '[ "$1" = --version ] || exit 1\n'
        'printf "gh version 2.106.0 (2026-11-25)\\n'
        'https://github.com/cli/cli/releases/tag/v2.106.0\\n"\n'
    )

    def test_prints_tool_versions_and_modes_outside_a_repository(self):
        wl_ver = self.wl("--version")[1][0].partition(" ")[2] or None
        py_ver = platform.python_version()
        git_ver = self.git("--version").split()[2]
        self.assertEqual(
            self.wl("env", cwd=self.dir),
            (
                0,
                [
                    f"wl {wl_ver or '-'}",
                    f"python {py_ver}",
                    f"git {git_ver}",
                    "gh 2.106.0",
                    "env -",
                ],
            ),
        )
        code, out = self.wl("env", "--json", cwd=self.dir)
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out[0]),
            {"wl": wl_ver, "python": py_ver, "git": git_ver, "gh": "2.106.0", "env": {}},
        )

    def test_lists_set_modes_in_table_order_and_rejects_local_or_no_gh_flags(self):
        modes = {
            "GH_PR_USER": "bot",
            "BRANCH": "other",
            "LOCAL": "1",
            "UPSTREAM": "1",
            "GH": "0",
            "APPLY": "1",
            "REVIEW": "",
            "WAIT": "1",
        }
        code, out = self.wl("env", cwd=self.dir, env=modes)
        self.assertEqual(code, 0)
        self.assertEqual(
            out[-1], "env APPLY=1 GH=0 LOCAL=1 BRANCH=other UPSTREAM=1 GH_PR_USER=bot"
        )
        code, out = self.wl(
            "env", cwd=self.dir, env={"JSON": "1", "LOCAL": "1", "BRANCH": "other"}
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            list(json.loads(out[0])["env"].items()),
            [("LOCAL", "1"), ("BRANCH", "other"), ("JSON", "1")],
        )
        self.assertEqual(self.wl("env", "--local")[0], 2)
        self.assertEqual(self.wl("env", "--no-gh")[0], 2)

    def test_env_prints_the_modes_alone_running_no_tool(self):
        bare = {**self.env, "PATH": "", "BIN": "1", "BRANCH": "other"}

        def wl_env(*args):
            p = subprocess.run(
                [sys.executable, WL, "env", "--env", *args],
                cwd=self.dir,
                env=bare,
                check=False,
                capture_output=True,
                text=True,
            )
            return p.returncode, p.stdout

        self.assertEqual(wl_env(), (0, "BRANCH=other BIN=1\n"))
        code, out = wl_env("--json")
        self.assertEqual(
            (code, json.loads(out)), (0, {"env": {"BRANCH": "other", "BIN": "1"}})
        )
        self.assertEqual(self.wl("env", "--env", cwd=self.dir), (0, ["-"]))

    def test_reports_missing_or_failing_gh_as_dash_and_null_and_fails_loud_without_git(self):
        tools = os.path.join(self.dir, "tools")
        os.makedirs(tools)
        os.symlink(shutil.which("git"), os.path.join(tools, "git"))

        def wl_env(path, *args):
            p = subprocess.run(
                [sys.executable, WL, "env", *args],
                cwd=self.dir,
                env={**self.env, "PATH": path},
                check=False,
                capture_output=True,
                text=True,
            )
            return p.returncode, p.stdout, p.stderr

        code, out, _ = wl_env(tools)
        self.assertEqual((code, out.splitlines()[3]), (0, "gh -"))
        code, out, _ = wl_env(tools, "--json")
        self.assertEqual((code, json.loads(out)["gh"]), (0, None))
        with open(os.path.join(self.dir, "bin", "gh"), "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        self.assertIn("gh -", self.wl("env", cwd=self.dir)[1])
        code, out, err = wl_env("")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("No such file or directory: 'git'", err)


if __name__ == "__main__":
    unittest.main()
