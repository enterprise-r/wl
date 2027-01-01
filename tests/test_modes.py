"""Tests for GH=0, LOCAL=1, and environment-variable modes."""

import json
import os
import re
import shutil
import subprocess
import unittest
from dataclasses import fields

from tests.fixture import FORK_GH, PR_OPEN_GH, SandboxCase
from wl.commands import COMMANDS
from wl.modes import Modes

README = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md")


class Table(unittest.TestCase):
    def test_modes_are_the_environment_column_of_the_readme_table_in_its_order(self):
        with open(README, encoding="utf-8") as f:
            column = re.findall(r"^\| `([A-Z_]+)=", f.read(), re.MULTILINE)
        self.assertEqual([f.name.upper() for f in fields(Modes)], list(dict.fromkeys(column)))


class Upstream(SandboxCase):
    """UPSTREAM=1 has wl work on o/r, the parent of origin, a fork owned by c: gh runs on it,
    and the workline's pull requests there are those from c."""

    gh = FORK_GH

    def setUp(self):
        super().setUp()
        self.fork(self.git("rev-parse", "origin/main"))
        self.env["UPSTREAM"] = "1"
        owners = ("o", "x", "c")
        prs = [
            {
                "number": n,
                "url": f"https://github.com/o/r/pull/{n}",
                "headRepositoryOwner": {"login": o},
            }
            for n, o in enumerate(owners)
        ]
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([{**pr, "isDraft": True} for pr in prs], f)

    def test_status_names_the_pull_request_from_the_fork_on_the_parent(self):
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["r#2 draft"]))
        listed = next(c for c in self.calls() if "pr list" in c)
        self.assertRegex(listed, r"^o/r pr list .*headRepositoryOwner")

    def test_a_maintainers_command_refuses_it_and_a_command_with_no_gh_leaves_it(self):
        for cmd in ("graft", "close"):
            self.assertEqual(self.wl(cmd)[0], 2)
            self.assertIn(f"{cmd} is for a maintainer, drop UPSTREAM=1", self.stderr)
        self.assertEqual(self.wl("dirty"), (0, ["-"]))
        self.assertEqual(self.wl("status", "--field", "pr", env={"GH": "0"}), (0, ["-"]))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bin", "calls")))

    def test_ready_folds_tags_pushes_to_the_fork_and_marks_the_parents_pr_ready(self):
        first = self.commit("f", "b\n", "Say b [#3]", "--no-gpg-sign")
        self.commit("f", "c\n", "fixup", "--no-gpg-sign", f"--fixup={first}")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        n = int(self.env["GIT_CONFIG_COUNT"])
        unsigning = {
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "commit.gpgsign",
            f"GIT_CONFIG_VALUE_{n}": "false",
        }
        self.assertEqual(self.wl("ready")[1][-1], "w ready (dry-run)")
        code, out = self.wl("ready", "--apply", env=unsigning)
        self.assertEqual((code, out[-1]), (0, "w ready"))
        self.assertEqual(
            self.git("log", "--format=%s %G?", "origin/main..origin/w"), "Say b [w #3] N"
        )
        self.assertIn("o/r pr edit 2 --body - Say b [w #3]", self.calls())
        self.assertIn("o/r pr ready 2", self.calls())
        self.commit("f", "d\n", "fixup", "--no-gpg-sign", "--fixup=HEAD")
        self.git("push", "-q", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        os.remove(os.path.join(self.dir, "bin", "calls"))
        self.assertEqual(self.wl("ready", "--no-gh", "--apply")[1][-1], "w pushed")
        self.assertEqual(
            self.git("log", "--format=%s %G?", "origin/main..origin/w"), "Say b [w #3] G"
        )
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bin", "calls")))
        self.fork("1" * 40)
        self.assertEqual(self.wl("ready"), (1, ["origin/main behind o/r's main, up it"]))

    def test_ready_individual_is_for_a_maintainer(self):
        expected = (1, ["ready --individual is for a maintainer, drop UPSTREAM=1"])
        self.assertEqual(self.wl("ready", "--individual"), expected)
        self.assertEqual(self.wl("ready", env={"INDIVIDUAL": "1"}), expected)

    def test_origin_not_a_fork_or_gh_failing_says_so(self):
        self.fork("", parent=None)
        self.assertEqual(self.wl("status"), (1, ["origin not a fork, drop UPSTREAM=1"]))
        self.assertEqual(self.wl("checks", env={"FAILS": "api graphql"}), (1, ["gh failed"]))


class NoGh(SandboxCase):
    """GH=0 runs the steps on git alone, the local branch in place of its pull request: gh is
    never called."""

    gh = """#!/bin/sh
echo "$*" >>"$(dirname "$0")/calls"
exit 1
"""

    def setUp(self):
        super().setUp()
        self.env["GH"] = "0"

    def wl(self, *args, env=None):
        got = super().wl(*args, env=env)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "bin", "calls")))
        return got

    def push(self):
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")

    def test_ready_folds_tags_and_pushes(self):
        first = self.commit("f", "b\n", "Say b [#3]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.push()
        self.assertEqual(self.wl("ready")[1][-1], "w pushed (dry-run)")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w pushed"))
        self.assertEqual(
            self.git("log", "--format=%s %G?", "origin/main..origin/w"), "Say b [w #3] G"
        )

    def test_ready_folds_an_amend_without_git_output(self):
        self.commit("f", "b\n", "Say b")
        self.git("commit", "-q", "--allow-empty", "-m", "amend! Say b", "-m", "Say b better")
        self.push()
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w pushed"))
        self.assertNotIn("detached HEAD", "\n".join(out))

    def test_a_branch_never_pushed_is_folded_pushed_and_lands(self):
        first = self.commit("f", "b\n", "Say b [#3]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.assertEqual(self.wl("ready")[1][-1], "w pushed (dry-run)")
        code, out = self.wl("ready", "--apply")
        self.assertEqual((code, out[-1]), (0, "w pushed"))
        self.assertEqual(self.git("rev-parse", "origin/w"), self.git("rev-parse", "HEAD"))
        self.assertEqual(
            self.git("log", "--format=%s %G?", "origin/main..HEAD"), "Say b [w #3] G"
        )
        self.assertEqual(self.wl("close", "--apply"), (0, ["w fast-forwarded", "w closed"]))
        self.assertEqual(self.git("log", "-1", "--format=%s", "origin/main"), "Say b [w #3]")

    def test_ready_local_skips_fetch_gh_and_push(self):
        del self.env["GH"]
        first = self.commit("f", "b\n", "Say b [#3]")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.push()
        remote_tip = self.git("rev-parse", "origin/w")
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "missing"))
        self.assertEqual(self.wl("ready", "--local")[1][-1], "w folded (dry-run)")
        code, out = self.wl("ready", "--local", "--apply")
        self.assertEqual((code, out[-1]), (0, "w folded"))
        self.assertEqual(
            self.git("log", "--format=%s %G?", "origin/main..HEAD"), "Say b [w #3] G"
        )
        self.assertEqual(self.git("rev-parse", "origin/w"), remote_tip)

    def test_ready_with_nothing_to_fold_does_nothing(self):
        self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.assertEqual(self.wl("ready", "--apply"), (0, ["-"]))

    def test_close_lands_with_no_pull_request(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.assertEqual(
            self.wl("close"), (0, ["w fast-forwarded (dry-run)", "w closed (dry-run)"])
        )
        self.assertEqual(self.wl("close", "--apply"), (0, ["w fast-forwarded", "w closed"]))
        self.assertEqual(self.git("rev-parse", "origin/main"), tip)
        self.assertEqual(self.git("branch", "--show-current"), "main")

    def test_close_refuses_what_ready_would_still_do(self):
        first = self.commit("f", "b\n", "Say b")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.push()
        code, out = self.wl("close", "--apply")
        self.assertEqual(code, 1)
        self.assertRegex(out[0], r"^fold [0-9a-f]+ fixup! Say b$")
        self.assertRegex(out[1], r"^tag [0-9a-f]+ Say b$")
        self.assertEqual(out[-1], "w not ready, run ready")
        self.commit("g", "g\n", "Add g [w]", "--no-gpg-sign")
        self.git("push", "-q", "origin", "w")
        self.assertEqual(self.wl("close", "--apply"), (1, ["w unsigned, sign it"]))
        self.assertEqual(self.git("rev-parse", "origin/main"), self.git("rev-parse", "main"))

    def test_pr_refuses(self):
        self.assertEqual(self.wl("pr"), (1, ["pr needs gh, drop GH=0"]))

    def test_the_pull_request_parts_are_skipped(self):
        self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.assertEqual(self.wl("status", "--field", "pr"), (0, ["-"]))
        self.assertEqual(self.wl("status", "--field", "pr", "--json"), (0, ['{"pr": null}']))
        self.assertEqual(self.wl("branches"), (0, ["w"]))
        self.assertEqual(self.wl("close", "--no-merge")[1][-1], "w discarded (dry-run)")

    def test_prune_judges_landed_by_git_alone(self):
        self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.git("push", "-q", "origin", "w:main")
        tip = self.git("rev-parse", "--short", "w")
        self.assertEqual(self.wl("prune"), (0, [f"deleted origin/w at {tip} (dry-run)"]))
        del self.env["GH"]
        self.assertEqual(self.wl("prune", "--local"), (0, ["-"]))

    def test_no_gh_is_the_option_of_gh_0(self):
        del self.env["GH"]
        self.assertEqual(self.wl("status", "--field", "pr", "--no-gh"), (0, ["-"]))

    def test_local_implies_gh_0(self):
        del self.env["GH"]
        self.commit("f", "b\n", "Say b [w]")
        self.push()
        self.assertEqual(self.wl("status", "--field", "pr", "--local"), (0, ["-"]))
        self.assertEqual(self.wl("prune", "--local"), (0, ["-"]))


class EnvModes(SandboxCase):
    """Environment variables select the same modes as CLI options."""

    gh = PR_OPEN_GH

    def test_local_json_and_bin_have_their_environment_form(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.assertEqual(
            self.wl("status", "--field", "branch", env={"JSON": "1"}),
            (0, ['{"branch": "w"}']),
        )
        self.git("switch", "-q", "main")
        self.commit("m", "m\n", "Main m")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        with open(os.path.join(self.repo, "f"), "w") as f:
            f.write("dirty\n")
        self.assertEqual(
            self.wl("rebase", env={"LOCAL": "1", "BIN": "1", "APPLY": "1"}),
            (0, ["w rebased onto origin/main"]),
        )

    def test_a_mode_a_command_does_not_take_is_refused(self):
        self.commit("f", "b\n", "Say b [w]")
        for mode in ("LOCAL", "JSON"):
            self.assertEqual(self.wl("push", env={mode: "1"}), (2, []))
            self.assertIn(f"push takes no {mode}=1", self.stderr)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/w"), "")

    def test_an_option_has_no_environment_form(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        options = {"MERGE": "0", "ONTO": "branch", "WAIT": "1", "ALL": "1", "DRAFT": "1"}
        close = self.wl("close", "--no-gh", env=options)
        self.assertEqual(close, self.wl("close", "--no-gh"))
        self.assertEqual(
            self.wl("close", "--no-gh", "--no-merge")[1][-1], "w discarded (dry-run)"
        )
        self.git("switch", "-q", "main")
        self.commit("m", "m\n", "Main m")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        self.assertEqual(
            self.wl("rebase", "--local", env=options), self.wl("rebase", "--local")
        )
        self.assertEqual(self.wl("rebase", "--local", "--onto", "branch"), (0, ["-"]))

    def test_pr_takes_its_options_on_the_command_line(self):
        self.commit("g", "g\n", "Add g [w]")
        self.git("push", "-q", "-u", "origin", "w")
        with open(os.path.join(self.dir, "bin", "prs"), "w") as f:
            json.dump([{"number": 5, "isDraft": False, "isCrossRepository": False}], f)
        self.assertEqual(
            self.wl("pr", env={"ALL": "1", "DRAFT": "1"}),
            (0, ["- Add g [w]", "#5 updated (dry-run)"]),
        )
        self.assertTrue(any(c.startswith("pr view ") for c in self.calls()))
        self.assertEqual(
            self.wl("pr", "--draft")[1][-1], "#5 updated, returned to draft (dry-run)"
        )
        os.remove(os.path.join(self.dir, "bin", "prs"))
        self.assertEqual(
            self.wl("pr", env={"DRAFT": "0"})[1][-1], "w opened as a draft (dry-run)"
        )
        code, out = self.wl("pr", "--closes", "12,13", "--replace-closes")
        self.assertEqual(code, 0)
        self.assertIn("Closes #12", out)
        self.assertIn("Closes #13", out)
        self.assertEqual(out[-1], "w opened as a draft (dry-run)")


class OnBranch(SandboxCase):
    """BRANCH=<w> acts only where <w> is checked out, and elsewhere prints nothing: branch,
    up and graft move to <w>, and news reads main anyway."""

    def test_no_command_acts_off_the_branch_asked_for(self):
        with open(os.path.join(self.repo, "new"), "w") as f:
            f.write("untracked\n")
        for name in COMMANDS.keys() - {"branch", "up", "graft", "news", "env"}:
            with self.subTest(name):
                self.assertEqual(self.wl(name, env={"BRANCH": "other", "APPLY": "1"}), (0, []))
        self.assertEqual(self.git("status", "--porcelain"), "?? new")

    def test_off_the_branch_text_and_json_print_nothing(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(
            self.wl("status", "--field", "branch", env={"BRANCH": "other"}), (0, [])
        )
        self.assertEqual(
            self.wl("status", "--field", "branch", env={"BRANCH": "other", "JSON": "1"}),
            (0, []),
        )
        self.assertEqual(self.wl("worklog", env={"BRANCH": "other"}), (0, []))
        self.assertEqual(self.wl("worklog", env={"BRANCH": "other", "JSON": "1"}), (0, []))
        self.assertEqual(
            self.wl("status", "--field", "branch", env={"BRANCH": "w"}), (0, ["w"])
        )

    def test_up_prints_nothing_where_it_does_not_join(self):
        self.assertEqual(self.wl("up", env={"BRANCH": "other"}), (0, []))
        self.assertEqual(self.wl("up", env={"BRANCH": "other", "JSON": "1"}), (0, []))
        self.git("switch", "-q", "main")
        self.assertEqual(self.wl("up", env={"BRANCH": "other"}), (0, []))
        self.assertEqual(self.wl("up"), (0, ["-"]))

    def test_workline_argument_is_the_option_of_branch(self):
        self.assertEqual(self.wl("branch"), (1, ["branch needs a workline"]))
        self.assertEqual(self.wl("branch", "v", env={"BRANCH": "other"}), (0, ["v"]))
        self.assertEqual(self.wl("push", "v")[0], 2)
        self.assertEqual(self.wl("branch", "v", "z")[0], 2)

    def test_branch_moves_to_the_workline_or_with_remote_only_to_one_that_exists(self):
        self.assertEqual(self.wl("branch", "--remote", env={"BRANCH": "missing"}), (0, []))
        self.assertEqual(
            self.wl("branch", env={"BRANCH": "missing", "REMOTE": "1"}), (0, ["missing"])
        )
        self.git("switch", "-q", "w")
        self.assertEqual(self.wl("branch", env={"BRANCH": "v"}), (0, ["v"]))
        self.assertEqual(self.git("branch", "--show-current"), "v")

    def test_branch_remote_says_when_origin_cannot_be_reached(self):
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "gone"))
        self.assertEqual(
            self.wl("branch", "--remote", env={"BRANCH": "v"}), (1, ["fetch failed"])
        )
        self.assertIn("fatal:", self.stderr)


class Unready(SandboxCase):
    """Where the checkout or origin is not as a step needs it, the step says so."""

    def test_with_no_origin_main_each_step_says_so(self):
        tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "-d", "refs/heads/main", cwd=self.origin)
        self.git("fetch", "-q", "--prune", "origin")
        self.git("branch", "-q", "-D", "main")
        for step, out in (
            (("push",), (1, ["no origin/main"])),
            (("pr",), (1, ["no origin/main"])),
            (("close", "--no-gh"), (1, ["no origin/main"])),
            (("ready", "--no-gh"), (1, ["no origin/main"])),
            (("fixup", tip), (1, ["no origin/main"])),
            (("sign",), (1, ["no origin/main"])),
            (("rebase",), (1, ["no origin/main"])),
            (("status", "--field", "main"), (0, ["no origin/main"])),
            (("worklog",), (0, ["no origin/main"])),
            (("news",), (0, ["no main"])),
        ):
            with self.subTest(step):
                self.assertEqual(self.wl(*step), out)
        self.git("push", "-q", "origin", "--delete", "w")
        self.assertEqual(self.wl("up"), (1, ["no origin/main"]))

    def test_branch_scope_finds_the_branch_being_rebased(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("switch", "-q", "main")
        self.commit("f", "c\n", "Main c")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "w")
        p = subprocess.run(
            ["git", "rebase", "origin/main"],
            check=False,
            cwd=self.repo,
            env=self.env,
            capture_output=True,
        )
        self.assertNotEqual(p.returncode, 0)
        msg = "rebase in progress, finish or abort it"
        self.assertEqual(self.wl("push", env={"BRANCH": "w"}), (1, [msg]))
        self.assertEqual(self.wl("push", env={"BRANCH": "other"}), (0, []))

    def test_a_git_older_than_2_45_stops_commands_that_act(self):
        self.commit("f", "b\n", "Say b [w]")
        real = shutil.which("git")
        shim = os.path.join(self.dir, "bin", "git")
        with open(shim, "w") as f:
            f.write(
                "#!/bin/sh\n"
                "for a; do last=$a; done\n"
                '[ "$last" = version ] && echo "git version 2.44.2" && exit 0\n'
                f'exec "{real}" "$@"\n'
            )
        os.chmod(shim, 0o755)
        self.assertEqual(self.wl("push"), (2, []))
        self.assertEqual(self.stderr, "wl: needs git 2.45 or newer\n")
        self.assertEqual(self.wl("worklog")[0], 0)

    def test_log_show_signature_and_hidden_untracked_config_do_not_break_wl(self):
        self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")
        n = int(self.env["GIT_CONFIG_COUNT"])
        exotic = {
            "GIT_CONFIG_COUNT": str(n + 2),
            f"GIT_CONFIG_KEY_{n}": "log.showSignature",
            f"GIT_CONFIG_VALUE_{n}": "true",
            f"GIT_CONFIG_KEY_{n + 1}": "status.showUntrackedFiles",
            f"GIT_CONFIG_VALUE_{n + 1}": "no",
        }
        self.assertEqual(self.wl("sign", "--local", env=exotic), (0, ["-"]))
        self.assertEqual(self.wl("ready", "--no-gh", env=exotic), (0, ["-"]))
        self.assertEqual(self.wl("close", "--no-gh", env=exotic)[0], 0)
        code, out = self.wl("worklog", "--json", env=exotic)
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out[0])["commits"][0]["subject"], "Say b")
        with open(os.path.join(self.repo, "untracked.txt"), "w") as f:
            f.write("u\n")
        self.assertEqual(self.wl("dirty", env=exotic), (0, ["?? untracked.txt"]))
        self.assertEqual(
            self.wl("reset", env=exotic), (0, ["?? untracked.txt", "reset (dry-run)"])
        )
        self.assertIn("dirty", self.wl("tips", env=exotic)[1][0])
        self.assertEqual(self.wl("reset", "--apply", env=exotic), (0, ["reset"]))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "untracked.txt")))

    def test_detached_steps_say_so(self):
        self.git("switch", "-q", "--detach")
        self.assertEqual(self.wl("push", env={"BRANCH": "w"}), (0, []))
        for step in ("checks", "up"):
            with self.subTest(step):
                self.assertEqual(self.wl(step), (1, ["detached"]))

    def test_tips_with_no_head_says_so(self):
        self.git("update-ref", "-d", "HEAD")
        self.assertEqual(self.wl("tips"), (1, ["no HEAD"]))

    def test_an_unreachable_origin_stops_every_step_that_fetches_in_the_user_locale(self):
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "gone"))
        italian = {"LC_ALL": "en_US.UTF-8", "LANGUAGE": "it"}
        for step in (
            "up",
            "rebase",
            "sign",
            "push",
            "pr",
            "ready",
            "close",
            "prune",
            "branches",
        ):
            with self.subTest(step):
                self.assertEqual(self.wl(step, env=italian), (1, ["fetch failed"]))
                self.assertIn("Impossibile leggere dal repository remoto", self.stderr)
        self.assertEqual(self.wl("status", "--field", "line"), (1, ["fetch failed"]))


class GhFails(SandboxCase):
    """Where gh fails, each step that asks it says so: here gh fails each call holding the word
    FAILS, prints what is not JSON for each holding GARBLES, and OUT for any other."""

    gh = """#!/bin/sh
case " $* " in
*" ${FAILS:-#} "*) exit 1 ;;
*" ${GARBLES:-#} "*) echo "{" ;;
*) echo "${OUT:-[]}" ;;
esac
"""
    PR = '[{"number": 5, "url": "u", "isDraft": true, "isCrossRepository": false}]'

    def setUp(self):
        super().setUp()
        self.tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")

    def test_each_step_says_gh_failed(self):
        for step, fails, out, said in (
            (("branches",), "list", "", []),
            (("prune", "--apply"), "list", "", []),
            (("close", "--apply"), "merged", "", []),
            (("close", "--apply"), "open", "", []),
            (("pr", "--apply"), "list", "", []),
            (("pr", "--apply"), "view", self.PR, []),
            (("ready", "--apply"), "list", "", []),
            (("ready", "--apply"), "view", self.PR, ["#5 u"]),
        ):
            with self.subTest(step=step, fails=fails):
                env = {"FAILS": fails, "OUT": out}
                self.assertEqual(self.wl(*step, env=env), (1, [*said, "gh failed"]))

    def test_close_discard_fails_when_gh_fails(self):
        self.assertEqual(
            self.wl("close", "--no-merge", env={"FAILS": "list"}),
            (1, [f"discarded {self.tip[:7]} Say b [w]", "gh failed"]),
        )
        self.assertEqual(
            self.wl("close", "--no-merge", "--apply", env={"FAILS": "list"}),
            (1, ["gh failed"]),
        )
        self.assertEqual(self.git("rev-parse", "w"), self.tip)

    def test_status_says_which_field_failed(self):
        self.assertEqual(
            self.wl("status", env={"FAILS": "list"}),
            (1, ["branch w", "dirty -", "line -", "main +1", "pr gh failed"]),
        )

    def test_gh_saying_what_is_not_json_or_a_list_fails(self):
        for env in ({"GARBLES": "list"}, {"OUT": "{}"}):
            with self.subTest(env):
                self.assertEqual(self.wl("branches", env=env), (1, ["gh failed"]))
        for env in ({"GARBLES": "graphql"}, {}):
            with self.subTest(env):
                env = {**env, "OUT": self.PR, "INDIVIDUAL": "1"}
                self.assertEqual(self.wl("ready", env=env), (1, ["#5 u", "gh failed"]))


class ExitCodes(SandboxCase):
    """Exit codes: 0 when work can go on, 1 when the user is needed, 2 when wl cannot run."""

    def test_clean_dry_runs_exit_0(self):
        first = self.commit("f", "b\n", "Unsigned", "--no-gpg-sign")
        self.commit("f", "c\n", "fixup", f"--fixup={first}")
        self.git("push", "-q", "-u", "origin", "w")
        self.git("update-ref", "refs/wl/lease/w", "origin/w")
        other = self.other("main")
        self.git("commit", "-q", "--allow-empty", "-m", "Main m", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        with open(os.path.join(self.repo, "scratch"), "w") as f:
            f.write("tmp\n")
        for step in (
            ("reset",),
            ("rebase",),
            ("sign",),
            ("close", "--no-merge", "--no-gh"),
        ):
            with self.subTest(step):
                code, out = self.wl(*step)
                self.assertEqual(code, 0, out)
                self.assertTrue(out[-1].endswith("(dry-run)"), out)
        self.assertEqual(self.wl("reset", "--apply")[0], 0)
        self.assertEqual(self.wl("rebase", "--local", "--apply")[0], 0)
        self.assertEqual(self.wl("sign", "--local", "--apply")[0], 0)
        self.assertEqual(self.wl("push", "--apply")[0], 0)
        for step in (("pr",), ("ready",)):
            with self.subTest(step):
                code, out = self.wl(*step)
                self.assertEqual(code, 0, out)
                self.assertTrue(out[-1].endswith("(dry-run)"), out)

    def test_auto_acting_push_and_up_stop_when_they_cannot_proceed_without_apply(self):
        self.commit("f", "b\n", "Say b [w]")
        self.assertEqual(self.wl("push")[0], 0)
        self.commit("g", "g\n", "Say g [w]")
        # Ahead of origin/w exits 0, so `wl up && wl push` goes on.
        self.assertEqual(self.wl("up"), (0, ["w ahead of origin/w, push it"]))
        self.assertEqual(self.wl("push")[0], 0)
        # A rewritten branch pushes only with --apply.
        self.git("commit", "-q", "--amend", "-m", "Say g2 [w]")
        self.assertEqual(self.wl("push")[0], 1)
        self.assertEqual(self.wl("push", "--apply")[0], 0)
        # A diverged branch resets only with --apply.
        other = self.other()
        self.git("commit", "-q", "--allow-empty", "-m", "Other [w]", cwd=other)
        self.git("push", "-q", "origin", "w", cwd=other)
        self.commit("h", "h\n", "Local [w]")
        self.assertEqual(self.wl("up")[0], 1)
        self.assertEqual(self.wl("up", "--apply")[0], 0)
        self.assertEqual(self.wl("unknown-cmd")[0], 2)


if __name__ == "__main__":
    unittest.main()
