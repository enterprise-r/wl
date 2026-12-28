"""Tests for graft."""

import json
import os
import unittest

from tests.fixture import SandboxCase

# gh for pull request 3: pr view prints bin/pr, then takes bin/next in its place when there is
# one; pr edit records the base it sets. FAIL names a call that fails.
GRAFT_GH = """#!/bin/sh
d=$(dirname "$0")
echo "$*" >>"$d/calls"
[ "$2" != "$FAIL" ] || exit 1
case "$2" in
view) cat "$d/pr"; [ ! -f "$d/next" ] || mv "$d/next" "$d/pr" ;;
edit) echo "$5" >"$d/base" ;;
esac
"""


class Graft(SandboxCase):
    """graft opens a workline on origin at a pull request's merge-base with origin/main and
    fast-forwards it to the pull request's head."""

    gh = GRAFT_GH

    def setUp(self):
        super().setUp()
        fork = self.other("main")
        with open(os.path.join(fork, "g"), "w") as f:
            f.write("g\n")
        self.git("add", "g", cwd=fork)
        self.git("-c", "commit.gpgsign=false", "commit", "-qm", "Add g", cwd=fork)
        self.git("push", "-q", "origin", "HEAD:refs/pull/3/head", cwd=fork)
        self.head = self.git("rev-parse", "HEAD", cwd=fork)
        self.pull()
        self.git("switch", "-q", "main")
        self.git("branch", "-q", "-D", "w")

    def pull(self, state="OPEN", draft=False, base="main", head=None, to="pr"):
        pr = {
            "state": state,
            "isDraft": draft,
            "baseRefName": base,
            "headRefOid": head or self.head,
        }
        with open(os.path.join(self.dir, "bin", to), "w") as f:
            json.dump(pr, f)

    def calls(self):
        with open(os.path.join(self.dir, "bin", "calls")) as f:
            return [line.split()[1] for line in f]

    def test_lists_then_grafts_onto_a_workline_tracking_origin(self):
        main = self.git("rev-parse", "main")
        dry = [
            f"x opened on origin at {main[:7]} (dry-run)",
            f"#3 at {self.head[:7]} merged into x (dry-run)",
        ]
        self.assertEqual(self.wl("graft", "3", "x"), (0, dry))
        self.assertEqual(self.calls(), ["view"])
        self.assertEqual(self.wl("graft", "3", "x", "--apply"), (0, [s[:-10] for s in dry]))
        self.assertEqual(self.calls(), ["view", "view", "edit", "view"])
        with open(os.path.join(self.dir, "bin", "base")) as f:
            self.assertEqual(f.read(), "x\n")
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD@{u}"), "origin/x")
        self.assertEqual(
            self.git("rev-parse", "HEAD", "origin/x"), f"{self.head}\n{self.head}"
        )
        self.assertEqual(self.git("log", "-1", "--format=%s %G?"), "Add g N")
        self.assertEqual(
            self.wl("sign"),
            (0, [f"{self.git('rev-parse', '--short', 'HEAD')} N Add g", "x signed (dry-run)"]),
        )

    def test_githubs_banner_on_the_new_workline_is_said_as_pr(self):
        self.github_origin()
        main = self.git("rev-parse", "main")
        out = [
            "!PR",
            f"x opened on origin at {main[:7]}",
            f"#3 at {self.head[:7]} merged into x",
        ]
        self.assertEqual(self.wl("graft", "3", "x", "--apply"), (0, out))
        self.assertEqual(self.stderr, "")

    def test_refuses_what_it_cannot_graft(self):
        needs = "graft needs a pull request number and a workline"
        for args, out in [
            ((), needs),
            (("3",), needs),
            (("x", "y"), needs),
            (("3", "main"), "main not a workline name"),
            (("3", "feat/x"), "feat/x not a workline name"),
        ]:
            self.assertEqual(self.wl("graft", *args), (1, [out]), args)
        self.assertEqual(
            self.wl("graft", "3", "x", env={"GH": "0"}), (1, ["graft needs gh, drop GH=0"])
        )
        self.git("branch", "-q", "v")
        self.assertEqual(self.wl("graft", "3", "v"), (1, ["v exists"]))
        self.git("push", "-q", "origin", "main:u")
        self.git("branch", "-q", "-D", "v")
        self.assertEqual(self.wl("graft", "3", "u"), (1, ["u exists"]))
        for pull, out in [
            ({"state": "MERGED"}, "#3 not open"),
            ({"draft": True}, "#3 is a draft"),
            ({"base": "w"}, "#3 not based on main"),
            ({"head": self.git("rev-parse", "main")}, "#3 moved since gh read it"),
        ]:
            self.pull(**pull)
            self.assertEqual(self.wl("graft", "3", "x"), (1, [out]))
        self.git("switch", "-q", "--orphan", "alone")
        self.commit("a", "a\n", "Begin elsewhere")
        self.git("push", "-q", "-f", "origin", "HEAD:refs/pull/3/head")
        self.pull(head=self.git("rev-parse", "HEAD"))
        self.assertEqual(self.wl("graft", "3", "x"), (1, ["#3 shares no history with main"]))
        self.assertEqual(self.calls(), ["view"] * 5)
        self.git("push", "-q", "origin", ":refs/pull/3/head")
        self.assertEqual(self.wl("graft", "3", "x"), (1, ["fetch failed"]))
        self.assertEqual(self.wl("graft", "3", "x", env={"FAIL": "view"}), (1, ["gh failed"]))
        self.git("update-ref", "-d", "refs/heads/main", cwd=self.origin)
        self.assertEqual(self.wl("graft", "3", "x"), (1, ["no origin/main"]))
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "gone"))
        self.assertEqual(self.wl("graft", "3", "x"), (1, ["fetch failed"]))

    def test_a_step_that_fails_says_what_it_left(self):
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("mine\n")
        self.assertEqual(self.wl("graft", "3", "x", "--apply"), (1, ["dirty"]))
        self.assertEqual(self.git("ls-remote", "origin", "x"), "")
        self.git("checkout", "f")
        main = self.git("rev-parse", "main")
        self.assertEqual(
            self.wl("graft", "3", "x", "--apply", env={"FAIL": "edit"}),
            (1, [f"x opened on origin at {main[:7]}", "#3 not retargeted, x left on origin"]),
        )
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as f:  # origin takes only new branches
            f.write(
                "#!/bin/sh\nwhile read old new ref; do case $old in *[!0]*) exit 1 ;; esac; done\n"
            )
        os.chmod(hook, 0o755)
        self.assertEqual(
            self.wl("graft", "3", "y", "--apply"),
            (
                1,
                [f"y opened on origin at {main[:7]}", "#3 not merged, left retargeted onto y"],
            ),
        )
        os.remove(hook)
        for b in "xy":
            self.assertEqual(self.git("ls-remote", "origin", b).split()[0], main)
        self.pull(head=main, to="next")  # the head moved after the fast-forward
        self.assertEqual(
            self.wl("graft", "3", "t", "--apply"),
            (
                1,
                [
                    f"t opened on origin at {main[:7]}",
                    f"#3 not at {self.head[:7]}, left retargeted onto t",
                ],
            ),
        )
        self.assertEqual(self.git("ls-remote", "origin", "t").split()[0], self.head)
        self.pull()
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("mine\n")
        out = [
            f"v opened on origin at {main[:7]}",
            f"#3 at {self.head[:7]} merged into v",
            "v blocked",
        ]
        self.assertEqual(self.wl("graft", "3", "v", "--apply"), (1, out))
        self.assertIn("would be overwritten", self.stderr)
        hooks = os.path.join(self.origin, "hooks")
        with open(os.path.join(hooks, "pre-receive"), "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(hooks, "pre-receive"), 0o755)
        self.assertEqual(
            self.wl("graft", "3", "z", "--apply"), (1, ["z not opened on origin"])
        )

    def test_grafts_at_the_merge_base_when_main_conflicts(self):
        start = self.git("rev-parse", "main")
        self.git("switch", "-q", "main")
        self.commit("g", "main's\n", "Add g on main")
        self.git("push", "-q", "origin", "main")
        self.assertEqual(
            self.wl("graft", "3", "x", "--apply"),
            (
                0,
                [
                    f"x opened on origin at {start[:7]}",
                    f"#3 at {self.head[:7]} merged into x",
                    "x not on origin/main, rebase it",
                ],
            ),
        )
        self.assertEqual(
            self.git("rev-parse", "HEAD", "origin/x"), f"{self.head}\n{self.head}"
        )
        self.assertEqual(self.wl("rebase", "--apply"), (1, ["x conflicts, rebase by hand"]))


if __name__ == "__main__":
    unittest.main()
