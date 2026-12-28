"""`.github/release-notes` prints a release's changelog section as its release notes."""

import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, ".github", "release-notes")

CHANGELOG = """\
# Changelog

Intro.

## [Unreleased]

## [1.1.0] - 202612.28

A summary hard-wrapped
over two lines.

### Fixed

- An entry hard-wrapped,
  its continuation indented.
- Another entry.

## [1.0.0] - 202612.24

The first release.

[unreleased]: https://example.com/compare/v1.1.0...HEAD
[1.1.0]: https://example.com/compare/v1.0.0...v1.1.0
[1.0.0]: https://example.com/releases/tag/v1.0.0
"""


def notes(version, changelog):
    p = subprocess.run([SCRIPT, version], input=changelog, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


class ReleaseNotes(unittest.TestCase):
    def test_the_section_after_unreleased_prints_each_paragraph_and_entry_on_one_line(self):
        self.assertEqual(
            notes("1.1.0", CHANGELOG),
            (
                0,
                "A summary hard-wrapped over two lines.\n\n### Fixed\n\n"
                "- An entry hard-wrapped, its continuation indented.\n- Another entry.\n",
                "",
            ),
        )

    def test_the_last_section_ends_at_the_comparison_links(self):
        changelog = (
            "## [Unreleased]\n\n## [1.0.0] - 202612.24\n\nThe first release.\n\n"
            "[unreleased]: https://example.com/compare/v1.0.0...HEAD\n"
            "[1.0.0]: https://example.com/releases/tag/v1.0.0\n"
        )
        self.assertEqual(notes("1.0.0", changelog), (0, "The first release.\n", ""))

    def test_a_release_that_does_not_follow_unreleased_is_refused(self):
        self.assertEqual(
            notes("1.0.0", CHANGELOG),
            (
                1,
                "",
                "release-notes: the heading after Unreleased is not 1.0.0: ## [1.1.0] - 202612.28\n",
            ),
        )

    def test_a_changelog_without_unreleased_is_refused(self):
        changelog = CHANGELOG.replace("## [Unreleased]\n\n", "")
        self.assertEqual(
            notes("1.1.0", changelog),
            (1, "", "release-notes: the heading after Unreleased is not 1.1.0: \n"),
        )

    def test_an_empty_section_is_refused(self):
        changelog = CHANGELOG.replace(
            "## [Unreleased]\n", "## [Unreleased]\n\n## [1.2.0] - 202612.29\n"
        )
        self.assertEqual(
            notes("1.2.0", changelog), (1, "", "release-notes: the 1.2.0 section is empty\n")
        )

    def test_curated_gfm_blocks_and_wrapped_issue_refs_stay_intact(self):
        changelog = """\
## [Unreleased]

```markdown
## [0.0.0] - ignored inside fence
```

## [1.2.0] - 202612.28

This release finishes the pipeline from
#95 and switches to lightweight tags.

> [!IMPORTANT]
> Requires git 2.45 or newer and
> gh 2.49 or newer.
>
> Second quoted paragraph.

Upgrade in two steps:

1. Update the checkout
   on main.
2. Re-run completion setup.

```sh
# update wl
wl -C ~/.local/share/wl up --apply

## not a heading
wl --version
```

| Old | New |
| --- | --- |
| annotated tags | lightweight `v*` tags |

- Multi-paragraph item,
  first paragraph.

  Second paragraph indented
  under the bullet.

  ```sh
  wl --version
  ```

---

Done.

[unreleased]: https://example.com/compare/v1.2.0...HEAD
[1.2.0]: https://example.com/compare/v1.1.0...v1.2.0
"""
        expected = """\
This release finishes the pipeline from #95 and switches to lightweight tags.

> [!IMPORTANT]
> Requires git 2.45 or newer and gh 2.49 or newer.
>
> Second quoted paragraph.

Upgrade in two steps:

1. Update the checkout on main.
2. Re-run completion setup.

```sh
# update wl
wl -C ~/.local/share/wl up --apply

## not a heading
wl --version
```

| Old | New |
| --- | --- |
| annotated tags | lightweight `v*` tags |

- Multi-paragraph item, first paragraph.

  Second paragraph indented under the bullet.

  ```sh
  wl --version
  ```

---

Done.
"""
        self.assertEqual(notes("1.2.0", changelog), (0, expected, ""))


if __name__ == "__main__":
    unittest.main()
