import os
import unittest

from tests.fixture import SandboxCase
from wl import refs


class Subject(unittest.TestCase):
    """A subject: an autosquash prefix, its text, and a tag in brackets with its issues."""

    def test_tag_examples(self):
        for subject, want in [
            ("Group dir cites in the diff [docs-review #44]", "docs-review"),
            ("Wrap Markdown at 95 columns [docs-review]", "docs-review"),
            ("Fix the count [#46]", None),
            ("Read argv[1]", None),
        ]:
            self.assertEqual(refs.tag(subject), want, subject)

    def test_a_tag_is_lowercase(self):
        self.assertIsNone(refs.tag("Name it [Read]"))

    def test_a_subject_parses_into_prefix_subject_tag_issues_and_workline(self):
        cases = [
            (
                "Group dir cites in the diff [docs-review #44 #45]",
                (
                    "Group dir cites in the diff",
                    None,
                    "docs-review",
                    ["#44", "#45"],
                    "docs-review",
                ),
            ),
            (
                "Wrap Markdown at 95 columns [docs-review]",
                ("Wrap Markdown at 95 columns", None, "docs-review", [], "docs-review"),
            ),
            (
                "Fix the typo [fix #12]",
                ("Fix the typo", None, "fix", ["#12"], None),
            ),
            (
                "Polish docs [bonus]",
                ("Polish docs", None, "bonus", [], None),
            ),
            (
                "fixup! Group dir cites [docs-review #44]",
                ("Group dir cites", "fixup!", "docs-review", ["#44"], "docs-review"),
            ),
            (
                "amend! Fix the count",
                ("Fix the count", "amend!", None, [], None),
            ),
            (
                "squash! Tidy [fix]",
                ("Tidy", "squash!", "fix", [], None),
            ),
            (
                "Fix the count [#46]",
                ("Fix the count [#46]", None, None, [], None),
            ),
            (
                "Read argv[1]",
                ("Read argv[1]", None, None, [], None),
            ),
        ]
        for subject, want in cases:
            self.assertEqual(refs.parse(subject), want, subject)

    def test_the_tag_is_appended_or_takes_the_issues(self):
        self.assertEqual(refs.tagged("Wrap Markdown", "w"), "Wrap Markdown [w]")
        self.assertEqual(
            refs.tagged("Fix the count [#46 #47]", "w"), "Fix the count [w #46 #47]"
        )
        self.assertEqual(refs.tagged("Read argv[1]", "w"), "Read argv[1] [w]")
        for kept in [
            "Fix the count [w #46]",
            "Moved here [v]",
            "fixup! Wrap Markdown",
            "squash! x",
            "amend! x",
            "",
        ]:
            self.assertEqual(refs.tagged(kept, "w"), kept)

    def test_a_pick_an_amend_rewords_is_left_to_it(self):
        for amend in ["pick b amend! Fix it [#4]", "fixup -C b # amend! Fix it [#4]"]:
            self.assertEqual(refs.todo(["pick a Fix it [#4]", amend])[0], "pick a Fix it [#4]")
        self.assertEqual(
            refs.todo(["pick a Fix it [#4]", "pick c Fix that"]),
            ["reword a Fix it [#4]", "reword c Fix that"],
        )

    def test_todo_ignores_gits_empty_marker_on_picks_and_amends(self):
        for marker in ("#", "\x01"):
            lines = [
                f"pick a # Keep [w] {marker} empty",
                "pick b # Fix it [#4]",
                f"fixup -C c # amend! Fix it [#4] {marker} empty",
            ]
            self.assertEqual(
                refs.todo(lines)[:2],
                [f"pick a # Keep [w] {marker} empty", "pick b # Fix it [#4]"],
            )

    def test_signed_adds_the_step_only_after_the_first_unrewritten_unsigned_pick(self):
        step = "git commit --amend --no-edit --gpg-sign"
        self.assertEqual(
            refs.signed(["pick aaaaaaa Say a [w]"], step, ["aaaaaaa1"]),
            ["pick aaaaaaa Say a [w]", f"exec {step}"],
        )
        self.assertEqual(
            refs.signed(
                ["pick aaaaaaa Say a [w]", "pick bbbbbbb Add b [w]", "pick ccccccc Add c [w]"],
                step,
                ["bbbbbbb1", "ccccccc1"],
            ),
            [
                "pick aaaaaaa Say a [w]",
                "pick bbbbbbb Add b [w]",
                f"exec {step}",
                "pick ccccccc Add c [w]",
            ],
        )
        for fold in ("fixup", "squash"):
            lines = [
                "pick aaaaaaa Say a [w]",
                f"{fold} ddddddd {fold}! Say a [w]",
                "pick bbbbbbb Add b [w]",
            ]
            self.assertEqual(refs.signed(lines, step, ["aaaaaaa1", "bbbbbbb1"]), lines)
        reworded = ["reword aaaaaaa Say a", "pick bbbbbbb Add b [w]"]
        self.assertEqual(refs.signed(reworded, step, ["bbbbbbb1"]), reworded)
        signed = ["pick aaaaaaa Say a [w]", "pick bbbbbbb Add b [w]"]
        self.assertEqual(refs.signed(signed, step, []), signed)


class Hooks(SandboxCase):
    """hooks/commit-msg, with wl on PATH, tags a workline's subjects, leaving main, merges, picks
    and folds alone."""

    def setUp(self):
        super().setUp()
        self.wl_hooks()

    def subject(self, rev="HEAD"):
        return self.git("log", "-1", "--format=%s", rev)

    def committed(self, message):
        """The subject of a commit of message, as the hook leaves it."""
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.subject()

    def test_main_and_a_branch_no_tag_could_name_are_left_alone(self):
        self.git("switch", "-q", "main")
        self.assertEqual(self.committed("Fix it"), "Fix it")
        for branch in ["fix/x", "Other"]:
            self.git("switch", "-q", "-c", branch, "main")
            self.assertEqual(self.committed("Fix it"), "Fix it")
        self.git("switch", "-q", "--detach", "main")
        self.assertEqual(self.committed("Fix it"), "Fix it")

    def test_a_workline_subject_gets_its_tag(self):
        self.assertEqual(self.committed("Wrap Markdown\n\nA body."), "Wrap Markdown [w]")
        self.assertEqual(self.git("log", "-1", "--format=%b"), "A body.")
        self.assertEqual(self.committed("Fix the count [#46]"), "Fix the count [w #46]")
        self.assertEqual(
            self.committed("fixup! Fix the count [w #46]"), "fixup! Fix the count [w #46]"
        )

    def test_a_merge_is_left_alone(self):
        self.committed("On w [#1]")
        self.git("switch", "-q", "-c", "v", "main")
        self.committed("On v [#2]")
        self.git("merge", "-q", "--no-ff", "w")
        self.assertEqual(self.subject(), "Merge branch 'w' into v")

    def test_a_subject_typed_in_the_editor_gets_its_tag(self):
        editor = os.path.join(self.repo, ".git", "editor")
        with open(editor, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\nprintf 'Wrap Markdown\\n# a comment\\n' > \"$1\"\n")
        os.chmod(editor, 0o755)
        self.git("commit", "-q", "--allow-empty", env={"GIT_EDITOR": editor})
        self.assertEqual(self.subject(), "Wrap Markdown [w]")

    def rebase(self, *args):
        editor = os.path.join(self.repo, ".git", "editor")
        with open(editor, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\nprintf 'Fix the count\\n' > \"$1\"\n")
        script = os.path.join(self.repo, ".git", "reword")
        with open(script, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\nsed s/^pick/reword/ "$1" > "$1.new" && mv "$1.new" "$1"\n')
        os.chmod(editor, 0o755)
        os.chmod(script, 0o755)
        self.git(
            "rebase", "-i", *args, env={"GIT_SEQUENCE_EDITOR": script, "GIT_EDITOR": editor}
        )

    def test_a_reword_during_a_rebase_is_read_against_the_branch_rebased(self):
        self.committed("Fix the count [#46]")
        self.rebase("main")
        self.assertEqual(self.subject(), "Fix the count [w]")

    def test_a_pick_keeps_its_subject(self):
        self.git("commit", "-q", "--allow-empty", "--no-verify", "-m", "Older")
        self.git("switch", "-q", "main")
        self.committed("Main moved")
        self.git("switch", "-q", "w")
        self.git("rebase", "main")
        self.assertEqual(self.subject(), "Older")
        self.git("switch", "-q", "-c", "v", "main")
        with open(os.path.join(self.repo, "f"), "w", encoding="utf-8") as f:
            f.write("f\n")
        self.git("add", "f")
        self.git("commit", "-q", "--no-verify", "-m", "Picked")
        self.git("switch", "-q", "w")
        self.git("cherry-pick", "v")
        self.assertEqual(self.subject(), "Picked")

    def test_a_rebase_of_a_detached_head_is_left_alone(self):
        self.committed("Fix the count [#46]")
        self.git("switch", "-q", "--detach")
        self.rebase("main")
        self.assertEqual(self.subject(), "Fix the count")


if __name__ == "__main__":
    unittest.main()
