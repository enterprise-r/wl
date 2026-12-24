"""Tests for graft."""

import json
import os
import unittest

from tests.fixture import Workline

# gh for pull request 3: pr view prints bin/pr; pr merge, refusing a head other than the
# pull request's, moves the base pr edit set to that head, as a rebase merge onto a base at it
# does. FAIL names a call that fails.
GRAFT_GH = """#!/bin/sh
d=$(dirname "$0")
o="$d/../origin"
echo "$*" >>"$d/calls"
[ "$2" != "$FAIL" ] || exit 1
case "$2" in
view) cat "$d/pr" ;;
edit) echo "$5" >"$d/base" ;;
merge)
  [ "$6" = "$(git --git-dir "$o" rev-parse refs/pull/3/head)" ] || exit 1
  git --git-dir "$o" update-ref "refs/heads/$(cat "$d/base")" refs/pull/3/head ;;
esac
"""


class Graft(Workline):
    """graft opens a workline on origin at origin/main and merges a pull request into it."""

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

    def pull(self, state="OPEN", draft=False, head=None):
        pr = {"state": state, "isDraft": draft, "headRefOid": head or self.head}
        with open(os.path.join(self.dir, "bin", "pr"), "w") as f:
            json.dump(pr, f)

    def calls(self):
        with open(os.path.join(self.dir, "bin", "calls")) as f:
            return [line.split()[1] for line in f]

    def test_lists_then_grafts_onto_a_workline_tracking_origin(self):
        dry = [
            "x opened on origin (dry-run)",
            f"#3 at {self.head[:7]} merged into x (dry-run)",
        ]
        self.assertEqual(self.wl("graft", "3", "x"), (0, dry))
        self.assertEqual(self.calls(), ["view"])
        self.assertEqual(self.wl("graft", "3", "x", "--apply"), (0, [s[:-10] for s in dry]))
        self.assertEqual(self.calls(), ["view", "view", "edit", "merge"])
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD@{u}"), "origin/x")
        self.assertEqual(self.git("log", "-1", "--format=%s %G?"), "Add g N")
        self.assertEqual(
            self.wl("sign"),
            (0, [f"{self.git('rev-parse', '--short', 'HEAD')} N Add g", "x signed (dry-run)"]),
        )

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
        ]:
            self.pull(**pull)
            self.assertEqual(self.wl("graft", "3", "x"), (1, [out]))
        self.assertEqual(self.wl("graft", "3", "x", env={"FAIL": "view"}), (1, ["gh failed"]))
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "gone"))
        self.assertEqual(self.wl("graft", "3", "x"), (1, ["fetch failed"]))

    def test_a_step_that_fails_says_what_it_left(self):
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("mine\n")
        self.assertEqual(self.wl("graft", "3", "x", "--apply"), (1, ["dirty"]))
        self.assertEqual(self.git("ls-remote", "origin", "x"), "")
        self.git("checkout", "f")
        self.assertEqual(
            self.wl("graft", "3", "x", "--apply", env={"FAIL": "edit"}),
            (1, ["x opened on origin", "#3 not retargeted, x left on origin"]),
        )
        self.pull(head=self.git("rev-parse", "main"))  # the head moved after gh read it
        self.assertEqual(
            self.wl("graft", "3", "y", "--apply"),
            (1, ["y opened on origin", "#3 not merged, left retargeted onto y"]),
        )
        for b in "xy":
            self.assertEqual(
                self.git("ls-remote", "origin", b).split()[0], self.git("rev-parse", "main")
            )
        self.pull()
        with open(os.path.join(self.repo, "g"), "w") as f:
            f.write("mine\n")
        out = ["v opened on origin", f"#3 at {self.head[:7]} merged into v", "v blocked"]
        self.assertEqual(self.wl("graft", "3", "v", "--apply"), (1, out))
        self.assertIn("would be overwritten", self.stderr)
        hooks = os.path.join(self.origin, "hooks")
        with open(os.path.join(hooks, "pre-receive"), "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(hooks, "pre-receive"), 0o755)
        self.assertEqual(
            self.wl("graft", "3", "z", "--apply"), (1, ["z not opened on origin"])
        )


if __name__ == "__main__":
    unittest.main()
