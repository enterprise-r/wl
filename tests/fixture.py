"""Shared command-level test fixture for wl: temp git repo, bare origin, SSH signing key, and
stub gh scripts.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin")
WL = os.environ.get("WL") or os.path.join(BIN, "wl")

# gh pr list: an open draft; gh pr ready says so on stderr, and gh pr view hints at waiting,
# as gh does.
GH = (
    "#!/bin/sh\n"
    '[ "$2" != list ] || echo \'[{"number": 5, "url": "https://github.com/o/r/pull/5", '
    '"isDraft": true, "isCrossRepository": false}]\'\n'
    '[ "$2" != ready ] || echo \'✓ Pull request o/r#5 is marked as "ready for review"\' >&2\n'
    '[ "$2" != view ] || printf \''
    "hint: if you need to wait for this pull request to be reviewed, merged, or closed before "
    "continuing, use this instead of polling:\\n"
    "    gh event listen --resource https://github.com/o/r/pull/5\\n"
    "  - See `gh event listen --help` for other event types.\\n' >&2\n"
)

# gh pr list --head runs jq over the stub's pull requests of that head.
STATUS_GH = """#!/bin/sh
while [ $# -gt 0 ]; do case $1 in -q) q=$2 ;; --head) h=$2 ;; esac; shift; done
exec jq -r --arg h "$h" "map(select(.headRefName == \\$h)) | $q" "$(dirname "$0")/prs"
"""

# gh pr list records calls and returns prs; pr create returns a URL.
PR_OPEN_GH = """#!/bin/sh
echo "$*" >>"$(dirname "$0")/calls"
case "$1 $2" in
"pr list") cat "$(dirname "$0")/prs" 2>/dev/null ;;
"pr create") echo https://github.com/o/r/pull/6 ;;
esac
exit 0
"""

# gh pr list runs jq over the stub's pull requests on its --base; gh pr checks --watch finishes
# them, as bin/finished has them, then as bin/later has them where there is one.
LANDING_GH = """#!/bin/sh
d=$(dirname "$0")
echo "$*" >>"$d/calls"
[ "$1 $2" != "${FAIL_GH:-}" ] || exit 1
case "$1 $2" in
  "pr checks") cp "$d/finished" "$d/prs"; [ ! -f "$d/later" ] || mv "$d/later" "$d/finished" ;;
  "api repos/"*/collaborators/*)
    case $2 in
      */m/permission) echo maintain ;;
      */a/permission) echo admin ;;
      */bot/permission) echo "gh: bot is not a user (HTTP 404)" >&2; exit 1 ;;
      *) echo write ;;
    esac ;;
  "pr list")
    case " $* " in
      *" merged "*) echo '[]' >"$d/merged"; set -- "$@" --file "$d/merged" ;;
      *) set -- "$@" --file "$d/prs" ;;
    esac
    while [ $# -gt 0 ]; do case $1 in -q) q=$2 ;; --file) f=$2 ;; --base) b=$2 ;; esac; shift; done
    exec jq -r --arg b "$b" "map(select((.baseRefName // \\$b) == \\$b)) | $q" "$f" ;;
esac
"""


STEP_GH = Path(__file__).with_name("step_gh.py").read_text()
FORK_GH = Path(__file__).with_name("fork_gh.py").read_text()


def review(login, state, sha, at="2026-01-01T00:00:00Z"):
    return {
        "author": {"login": login},
        "state": state,
        "commit": {"oid": sha},
        "submittedAt": at,
    }


def check_run(name, conclusion="SUCCESS", status="COMPLETED", started="2026-01-01T00:00:00Z"):
    return {
        "__typename": "CheckRun",
        "workflowName": "Test",
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "startedAt": started,
    }


class SandboxCase(unittest.TestCase):
    """A checkout on workline w, with origin a bare repository and gh the stub GH."""

    gh = GH

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="wl-")
        self.addCleanup(shutil.rmtree, self.dir)
        key = os.path.join(self.dir, "key")
        subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "t@t", "-f", key], check=True
        )
        # Some container/sandbox filesystems leave the generated key 0644, which git rejects.
        os.chmod(key, 0o600)
        with open(key + ".pub") as f, open(os.path.join(self.dir, "signers"), "w") as s:
            s.write("t@t " + f.read())
        os.makedirs(os.path.join(self.dir, "bin"))
        with open(os.path.join(self.dir, "bin", "gh"), "w") as f:
            f.write(self.gh)
        os.chmod(os.path.join(self.dir, "bin", "gh"), 0o755)
        config = {
            "user.name": "t",
            "user.email": "t@t",
            "commit.gpgsign": "true",
            "gpg.format": "ssh",
            "user.signingkey": key,
            "gpg.ssh.allowedSignersFile": os.path.join(self.dir, "signers"),
            "core.hooksPath": os.devnull,
            "init.defaultBranch": "main",
        }
        outer = (
            "GIT_DIR",
            "GIT_INDEX_FILE",
            "GIT_WORK_TREE",
            # Overrides GIT_CONFIG_COUNT when set by a caller (e.g. commit.gpgsign=false).
            "GIT_CONFIG_PARAMETERS",
            "APPLY",
            "GH",
            "BRANCH",
            "LOCAL",
            "JSON",
            "BIN",
            "REVIEW",
            "INDIVIDUAL",
            "GH_PR_USER",
            "UPSTREAM",
            "PROJECT",
            "WL_COMMAND",
        )
        self.env = {
            **{k: v for k, v in os.environ.items() if k not in outer},
            "PATH": os.path.join(self.dir, "bin") + os.pathsep + os.environ["PATH"],
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_EDITOR": "true",
            "GIT_CONFIG_COUNT": str(len(config)),
            **{
                f"GIT_CONFIG_{k}_{i}": v
                for i, kv in enumerate(config.items())
                for k, v in zip(("KEY", "VALUE"), kv)
            },
        }
        self.origin, self.repo = (
            os.path.join(self.dir, "origin"),
            os.path.join(self.dir, "repo"),
        )
        self.git("init", "-q", "--bare", self.origin, cwd=self.dir)
        self.git("clone", "-q", self.origin, self.repo, cwd=self.dir)
        self.commit("f", "a\n", "Start")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "-c", "w")

    def git(self, *args, cwd=None, env=None):
        return subprocess.run(
            ["git", *args],
            cwd=cwd or self.repo,
            env={**self.env, **(env or {})},
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self, name, text, message, *args):
        with open(os.path.join(self.repo, name), "w") as f:
            f.write(text)
        self.git("add", name)
        self.git("commit", "-q", *args, "-m", message)
        return self.git("rev-parse", "HEAD")

    def wl(self, *args, cwd=None, env=None, timeout=None):
        p = subprocess.run(
            [WL, *args],
            cwd=cwd or self.repo,
            env={**self.env, **(env or {})},
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        self.assertNotIn("✓", p.stderr)  # gh notices stay off stderr
        self.assertNotIn("hint:", p.stderr)
        self.stderr = p.stderr
        return p.returncode, p.stdout.strip().splitlines()

    def refused(self, why, cwd=None):
        """The line push says when it will not replace origin/w, as it is fetched in cwd."""
        tip = self.git("rev-parse", "--short", "origin/w", cwd=cwd)
        return f"w {why}, rebase it or git push --force-with-lease=w:{tip} origin w"

    def members(self, *args):
        code, out = self.wl(*args, "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(out), 1, out)
        obj = json.loads(out[0])
        self.assertIsInstance(obj, dict)
        return obj

    def failing_hook(self, name):
        """The env under which git's hook name exits 1 without a word."""
        hooks = os.path.join(self.dir, "hooks")
        os.makedirs(hooks, exist_ok=True)
        with open(os.path.join(hooks, name), "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(hooks, name), 0o755)
        return self.hooks_path(hooks)

    def failing_git(self, words):
        """The env under which git fails when its arguments have words in a row."""
        shim = os.path.join(self.dir, "bin", "git")
        real = shutil.which("git")
        with open(shim, "w") as f:
            f.write(
                f'#!/bin/sh\ncase " $* " in *" ${{FAIL_GIT:-none}} "*) '
                f'echo "fatal: injected" >&2; exit 1 ;; esac\nexec {real} "$@"\n'
            )
        os.chmod(shim, 0o755)
        return {"FAIL_GIT": words}

    def hooks_path(self, hooks):
        """The env under which git runs the hooks in folder hooks."""
        n = int(self.env["GIT_CONFIG_COUNT"])
        return {
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "core.hooksPath",
            f"GIT_CONFIG_VALUE_{n}": hooks,
        }

    def wl_hooks(self):
        """Run git under wl's own hooks, with the wl under test on PATH as they expect."""
        with open(os.path.join(self.dir, "bin", "wl"), "w", encoding="utf-8") as f:
            f.write(f'#!/bin/sh\nexec "{WL}" "$@"\n')
        os.chmod(os.path.join(self.dir, "bin", "wl"), 0o755)
        self.env.update(self.hooks_path(os.path.join(os.path.dirname(BIN), "hooks")))

    def refusing_origin(self):
        """Make origin refuse a push of refs/heads/$REFUSE, saying $SAYS."""
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write(
                "#!/bin/sh\nwhile read old new ref; do\n"
                '  [ "$ref" != "refs/heads/$REFUSE" ] || { echo "$SAYS"; exit 1; }\ndone\n'
            )
        os.chmod(hook, 0o755)

    def github_origin(self):
        """Make origin say $BEFORE, then GitHub's banner for each branch a push creates, as
        GitHub does, then $AFTER."""
        hook = os.path.join(self.origin, "hooks", "post-receive")
        with open(hook, "w") as f:
            f.write(
                '#!/bin/sh\nprintf %b "${BEFORE:-}"\nwhile read old new ref; do\n'
                "  case $old in *[!0]*) continue ;; esac\n  b=${ref#refs/heads/}\n"
                "  printf '\\nCreate a pull request for '\\''%s'\\'' on GitHub by visiting:\\n'"
                ' "$b"\n'
                "  printf '     https://github.com/o/r/pull/new/%s\\n\\n' \"$b\"\n"
                'done\nprintf %b "${AFTER:-}"\n'
            )
        os.chmod(hook, 0o755)

    def calls(self):
        """The gh calls the stub recorded."""
        with open(os.path.join(self.dir, "bin", "calls")) as f:
            return f.read().splitlines()

    def fork(self, main, parent="o/r"):
        """Make origin c/r, owned by c, a fork of parent, its main at main, in bin/repo for gh's
        api graphql."""
        found = parent and {"nameWithOwner": parent, "ref": {"target": {"oid": main}}}
        with open(os.path.join(self.dir, "bin", "repo"), "w") as f:
            json.dump({"nameWithOwner": "c/r", "owner": {"login": "c"}, "parent": found}, f)

    def other(self, branch="w"):
        """A second clone on branch, to move origin/<branch>."""
        other = os.path.join(self.dir, f"other-{branch}")
        if not os.path.exists(other):
            self.git("clone", "-q", "-b", branch, self.origin, other, cwd=self.dir)
        return other


class PullRequestCase(SandboxCase):
    """A pushed workline with configurable PR checks, reviews, and closing issues."""

    gh = LANDING_GH

    def setUp(self):
        super().setUp()
        self.tip = self.commit("f", "b\n", "Say b [w]")
        self.git("push", "-q", "-u", "origin", "w")

    def prs(
        self,
        *checks,
        name="prs",
        updated="2026-01-01T00:00:00Z",
        decision="",
        reviews=(),
        head=None,
    ):
        pr = {
            "number": 5,
            "url": "https://github.com/o/r/pull/5",
            "headRefOid": self.tip if head is None else head,
            "isDraft": False,
            "reviewDecision": decision,
            "reviews": list(reviews),
            "isCrossRepository": False,
            "statusCheckRollup": list(checks),
            "updatedAt": updated,
            "closingIssuesReferences": [
                {"number": 94, "repository": {"name": "r", "owner": {"login": "o"}}}
            ],
        }
        with open(os.path.join(self.dir, "bin", name), "w") as f:
            json.dump([pr], f)
