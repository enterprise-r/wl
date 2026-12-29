"""Help text, derived from each command's docstring and OPTS."""

import shlex
from pathlib import Path

from .commands import COMMANDS, GROUPS

# option: (value, environment form, effect)
OPTIONS = {
    "--apply": ("", "APPLY=1", "carry out what is otherwise a dry run"),
    "--onto": ("main|branch", "", "branch stops after origin/<w>; default main"),
    "--closes": ("<list>", "", "issues to add as Closes lines"),
    "--replace-closes": ("", "", "drop the Closes lines already there"),
    "--draft": ("", "", "return an open pull request to draft"),
    "--upstream": ("", "UPSTREAM=1", "work on the parent of origin, a fork"),
    "--individual": ("", "INDIVIDUAL=1", "push and check one commit at a time"),
    "--wait": ("", "", "wait until the checks finish"),
    "--no-merge": ("", "", "discard the workline with its commits"),
    "--review": ("", "REVIEW=1", "land only what a maintainer approved, as it was"),
    "--remote": ("", "", "switch only where <w> exists locally or on origin"),
    "--field": ("<name>", "", "only branch, dirty, line, main or pr"),
    "--tip": ("<line>", "", "the line of wl tips to detach at"),
    "--prefix": ("<dir>", "", "directory to prepend to the paths"),
    "--worktree": ("", "", "diff from the merge base to the working tree"),
    "--env": ("", "", "only the modes set, running no tool"),
    "--local": ("", "LOCAL=1", "run without the network: no fetch, push or gh"),
    "--no-gh": ("", "GH=0", "run without GitHub: no gh call"),
    "--json": ("", "JSON=1", "print one JSON object"),
}


def _summary(handler):
    return handler.__doc__.splitlines()[0].split(": ", 1)[1].rstrip(".")


def overview():
    lines = ["usage: wl [-C <path>] <command> [options]"]
    for title, commands in GROUPS.items():
        lines += ["", f"{title}:"]
        lines += [f"  {name:<9} {_summary(h)}" for name, h in commands.items()]
    lines += [
        "",
        "Git hook:",
        "  commit-msg <file>  append the workline tag to the commit subject",
        "",
        "Shell:",
        "  completion bash    print the bash completion script",
        "",
        "wl <command> --help lists its options. Rewriting, landing and deleting need",
        "--apply: without it they print what they would do, marked (dry-run). push and",
        "up act at once when they only fast-forward, and close when the workline has",
        "landed. The README lists every mode.",
        "",
        "To update wl, run:",
        f"# wl -C {_checkout()} up",
    ]
    return "\n".join(lines)


def _checkout():
    """wl's own checkout, for a shell, from ~ when it is in the home directory."""
    path, home = Path(__file__).resolve().parent.parent, Path.home().resolve()
    if path.is_relative_to(home):
        return "~/" + shlex.quote(str(path.relative_to(home)))
    return shlex.quote(str(path))


def command(name):
    handler = COMMANDS[name]
    args = [
        getattr(handler, "PULL", ""),
        getattr(handler, "WORKLINE", ""),
        getattr(handler, "TARGET", ""),
        "[options]" if handler.OPTS else "",
    ]
    lines = [" ".join(["usage: wl", name, *filter(None, args)]), "", _summary(handler)]
    rows = []
    for option, (value, env, effect) in OPTIONS.items():
        if option not in handler.OPTS:
            continue
        rows.append((f"{option} {value}".rstrip(), effect + (f" [{env}]" if env else "")))
    if rows:
        width = max(len(flag) for flag, _ in rows)
        lines += ["", *(f"  {flag:<{width}}  {effect}" for flag, effect in rows)]
    return "\n".join(lines)


def completion():
    return "usage: wl completion <shell>\n\nprint the completion script for a shell (bash)"
