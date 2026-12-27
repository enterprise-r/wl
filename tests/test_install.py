import os
import shutil
import subprocess

from tests.fixture import SandboxCase

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Install(SandboxCase):
    """install.sh from origin, a wl release history tagged v0.2.0 and v0.10.0, and a tag
    that names no release."""

    def setUp(self):
        super().setUp()
        self.git("switch", "-q", "main")
        for part in ("bin", "wl", "skills"):
            shutil.copytree(
                os.path.join(ROOT, part),
                os.path.join(self.repo, part),
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        self.git("add", ".")
        self.git("commit", "-q", "-m", "Add wl")
        self.git("tag", "v0.2.0")
        self.commit("f", "b\n", "Say b")
        self.git("tag", "v0.10.0")
        self.git("tag", "demo")
        self.git("push", "-q", "--tags", "origin", "main")
        self.home = os.path.join(self.dir, "home")
        os.makedirs(self.home)
        self.data = os.path.join(self.home, ".local", "share")
        self.checkout = os.path.join(self.data, "wl")
        self.completions = os.path.join(self.data, "bash-completion", "completions", "wl")
        self.skills = [
            os.path.join(self.home, d, "skills", "wl") for d in (".agents", ".claude")
        ]
        self.link = os.path.join(self.home, ".local", "bin", "wl")
        self.env = {
            **{
                k: v
                for k, v in self.env.items()
                if k not in ("XDG_DATA_HOME", "BASH_COMPLETION_USER_DIR")
            },
            "HOME": self.home,
            "WL_REPO": self.origin,
        }

    def install(self, answers="", *args):
        p = subprocess.run(
            [os.path.join(ROOT, "install.sh"), *args],
            input=answers,
            env=self.env,
            check=False,
            capture_output=True,
            text=True,
        )
        self.stderr = p.stderr
        return p.returncode, p.stdout.splitlines()

    def test_defaults_install_main_with_completions_and_skill(self):
        self.assertEqual(
            self.install("\n\n\n"),
            (
                0,
                [
                    f"installed {self.link}",
                    f"installed {self.completions}",
                    *(f"installed {s}" for s in self.skills),
                    f"wl main in {self.checkout}",
                    "update: wl -C ~/.local/share/wl up --apply",
                    f"uninstall: {self.checkout}/install.sh --uninstall",
                ],
            ),
        )
        self.assertIn(
            "Check out (main v0.10.0 v0.2.0 or another branch) [main]: ", self.stderr
        )
        self.assertIn(f"put {os.path.dirname(self.link)} on PATH", self.stderr)
        loaded = subprocess.run(
            ["bash", "-c", f'source "{self.completions}" && complete -p wl'],
            check=False,
            env={
                **self.env,
                "PATH": os.path.dirname(self.link) + os.pathsep + self.env["PATH"],
            },
            capture_output=True,
            text=True,
        )
        self.assertEqual(loaded.stdout, "complete -F _wl wl\n", loaded.stderr)
        for s in self.skills:
            self.assertTrue(os.path.isfile(os.path.join(s, "SKILL.md")))
        self.assertEqual(sorted(os.listdir(self.home)), [".agents", ".claude", ".local"])

    def test_update_line_names_a_checkout_outside_home_in_full(self):
        data = os.path.join(self.dir, "data")
        self.env["XDG_DATA_HOME"] = data
        code, out = self.install("\n\n\n")
        self.assertEqual((code, out[-2]), (0, f"update: wl -C {data}/wl up --apply"))

    def test_rerun_moves_to_a_tag_and_drops_what_is_declined(self):
        self.install("\n\n\n")
        self.assertEqual(
            self.install("v0.2.0\nnone\nno\n"),
            (
                0,
                [
                    f"installed {self.link}",
                    f"removed {self.completions}",
                    *(f"removed {s}" for s in self.skills),
                    f"wl v0.2.0 in {self.checkout}",
                    "update: run the installer again for another tag",
                    f"uninstall: {self.checkout}/install.sh --uninstall",
                ],
            ),
        )
        self.assertEqual(
            self.git("rev-parse", "HEAD", cwd=self.checkout),
            self.git("rev-parse", "v0.2.0^{commit}"),
        )
        self.assertFalse(os.path.lexists(self.completions))
        self.assertFalse(any(os.path.lexists(s) for s in self.skills))
        self.assertEqual(self.install("main\nnone\nno\n")[0], 0, self.stderr)
        self.assertEqual(self.git("branch", "--show-current", cwd=self.checkout), "main")

    def test_rerun_or_the_update_line_on_main_fast_forwards(self):
        self.install("\n\n\n")
        tip = self.commit("f", "c\n", "Say c")
        self.git("push", "-q", "origin", "main")
        self.assertEqual(self.install("main\nbash\nyes\n")[0], 0, self.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.checkout), tip)
        tip = self.commit("f", "d\n", "Say d")
        self.git("push", "-q", "origin", "main")
        up = subprocess.run(
            [self.link, "-C", self.checkout, "up", "--apply"],
            cwd=self.home,
            check=False,
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(up.returncode, 0, up.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.checkout), tip)

    def test_installs_an_unlisted_branch_and_follows_its_force_push(self):
        self.git("switch", "-q", "-c", "next")
        tip = self.commit("f", "n\n", "Say n")
        self.git("push", "-q", "origin", "next")
        code, out = self.install("next\n\n\n")
        self.assertEqual((code, out[-3]), (0, f"wl next in {self.checkout}"))
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.checkout), tip)
        self.git("commit", "-q", "--amend", "-m", "Say n again")
        self.git("push", "-q", "--force", "origin", "next")
        self.assertEqual(self.install("next\n\n\n")[0], 0, self.stderr)
        self.assertEqual(
            self.git("rev-parse", "HEAD", cwd=self.checkout), self.git("rev-parse", "next")
        )

    def test_install_replaces_a_file_not_its_own_with_a_warning(self):
        os.makedirs(os.path.dirname(self.link))
        with open(self.link, "w") as f:
            f.write("#!/bin/sh\n")
        self.assertEqual(self.install("\n\n\n")[0], 0, self.stderr)
        self.assertIn(
            f"replacing {self.link}, not installed from {self.checkout}", self.stderr
        )
        self.install("\n\n\n")
        self.assertNotIn("replacing", self.stderr)

    def test_a_directory_in_the_way_stops_the_install_before_any_write(self):
        os.makedirs(os.path.join(self.skills[1], "mine"))
        self.assertEqual(self.install("\n\n\n"), (1, []))
        self.assertIn(
            f"{self.skills[1]} is a directory: remove it, then run again", self.stderr
        )
        self.assertTrue(os.path.isdir(os.path.join(self.skills[1], "mine")))
        for path in (self.checkout, self.link, self.completions, self.skills[0]):
            self.assertFalse(os.path.lexists(path), path)
        self.assertEqual(self.install("\n\nno\n")[0], 0, self.stderr)

    def test_uninstall_removes_what_it_installed_and_keeps_the_checkout(self):
        self.install("\n\n\n")
        with open(self.completions, "w") as f:
            f.write("complete -F _mine wl\n")
        self.assertEqual(
            self.install("", "--uninstall"),
            (
                0,
                [
                    f"removed {self.link}",
                    *(f"removed {s}" for s in self.skills),
                    f"wl stays in {self.checkout}; remove it with: rm -rf {self.checkout}",
                ],
            ),
        )
        self.assertTrue(os.path.isfile(self.completions))
        self.assertTrue(os.path.isdir(os.path.join(self.checkout, ".git")))
        shutil.rmtree(self.checkout)
        self.assertEqual(self.install("", "--uninstall"), (0, []))
        self.assertEqual(self.install("", "--uninstal")[0], 1)
        self.assertIn("usage: install.sh [--uninstall]", self.stderr)

    def test_asks_again_until_a_choice_and_fails_with_no_answer(self):
        self.assertEqual(self.install("demo\nv9\n")[0], 1)
        self.assertEqual(self.stderr.count("Check out"), 3)
        self.assertIn("no answer: run it as bash <(curl ...)", self.stderr)
        self.assertFalse(os.path.lexists(self.checkout))
