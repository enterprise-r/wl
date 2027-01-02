"""Tests for what push and pr decide, on a snapshot made by hand."""

import unittest
from types import SimpleNamespace

from wl.cli import Options
from wl.commands.publish import pr, push
from wl.plan import Plan, Refusal


def snapshot(**facts):
    """A signed workline w on origin/main, pushed, with no pull request, but for facts."""
    seen = {
        "branch": "w",
        "main": "m",
        "tip": "b",
        "remote": "b",
        "pr": {},
        "off_main": None,
        "has_remote": True,
        "unsigned": [],
        "sign_first": "w unsigned, sign it" if facts.get("unsigned") else None,
        "lease_refusal": [],
        "replaced": ["origin Say a", "local Say b"],
        "pr_body": "- Say b",
        **facts,
    }
    values = ("branch", "main", "tip", "remote", "pr")
    return SimpleNamespace(
        **{k: v if k in values else lambda *_, v=v: v for k, v in seen.items()}
    )


class DecideCase(unittest.TestCase):
    def refuses(self, decision, *lines):
        self.assertIsInstance(decision, Refusal)
        self.assertEqual(decision.lines, lines)

    def plans(self, decision, *steps, blocks=False):
        """decision takes steps, each (done, the lines of its preview, always)."""
        self.assertIsInstance(decision, Plan)
        seen = [(s.done, s.preview() if s.preview else [], s.always) for s in decision.steps]
        self.assertEqual(seen, [*steps])
        self.assertEqual(decision.blocks, blocks)


class Push(DecideCase):
    def decide(self, upstream=False, **facts):
        return push.decide(snapshot(**facts), Options(upstream=upstream))

    def test_a_pushed_tip_has_only_its_lease_saved(self):
        self.plans(self.decide(unsigned=["b"]), ("-", [], True))

    def test_a_new_or_fast_forwarded_branch_needs_no_apply(self):
        for remote in (None, "a"):
            self.plans(self.decide(remote=remote), ("w pushed", [], True))

    def test_a_rewrite_waits_for_apply(self):
        rewrite = self.decide(remote="a", has_remote=False)
        listed = ["origin Say a", "local Say b"]
        self.plans(rewrite, ("w pushed", listed, False), blocks=True)

    def test_a_rewrite_over_no_lease_is_refused(self):
        why = ["origin a Say a", "w never up"]
        self.refuses(self.decide(remote="a", has_remote=False, lease_refusal=why), *why)

    def test_unsigned_commits_are_pushed_only_upstream(self):
        self.refuses(self.decide(remote="a", unsigned=["b"]), "w unsigned, sign it")
        pushed = self.decide(remote="a", unsigned=["b"], upstream=True)
        self.plans(pushed, ("w pushed", [], True))


class Pr(DecideCase):
    def decide(self, draft=False, upstream=False, **facts):
        return pr.decide(snapshot(**facts), Options(draft=draft, upstream=upstream))

    def test_what_cannot_be_proposed_is_refused(self):
        for facts, why in (
            (
                {"off_main": "w not on origin/main, rebase it"},
                "w not on origin/main, rebase it",
            ),
            ({"unsigned": ["b"]}, "w unsigned, sign it"),
            ({"remote": None}, "w not pushed, push it"),
            ({"remote": "a"}, "w ahead of origin/w, push it"),
            ({"remote": "a", "has_remote": False}, "w differs from origin/w, push it"),
        ):
            with self.subTest(why):
                self.refuses(self.decide(**facts), why)

    def test_it_is_opened_as_a_draft_or_updated(self):
        self.plans(self.decide(), ("w opened as a draft", ["- Say b"], False))
        for draft, is_draft, done in (
            (False, False, "#5 updated"),
            (True, True, "#5 updated"),
            (True, False, "#5 updated, returned to draft"),
        ):
            open_pr = {"number": 5, "isDraft": is_draft}
            self.plans(self.decide(draft=draft, pr=open_pr), (done, ["- Say b"], False))

    def test_upstream_needs_no_signature(self):
        self.plans(
            self.decide(upstream=True, unsigned=["b"]),
            ("w opened as a draft", ["- Say b"], False),
        )
