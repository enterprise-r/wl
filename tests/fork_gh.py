#!/usr/bin/env python3
"""A gh for origin c/r, a fork of o/r, from the files beside it in bin/.

- Each call is a line of calls: the GH_REPO it ran on, then its arguments, on one line.
- FAILS, as "<command> <subcommand>", fails that call, saying SAYS on stderr.
- api graphql prints repo, as SandboxCase.fork writes it; pr list prints prs, [] without.
- pr view prints body; pr create prints the URL of pull request 6.
- repo sync pushes main to origin from the clone upstream names, when it names one.
"""

import os
import subprocess
import sys

BIN = os.path.dirname(os.path.abspath(__file__))


def read(name, default=""):
    path = os.path.join(BIN, name)
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return f.read()


args = sys.argv[1:]
with open(os.path.join(BIN, "calls"), "a") as f:
    f.write(" ".join([os.environ.get("GH_REPO", ""), *args]).replace("\n", " ") + "\n")
call = " ".join(args[:2])
if call == os.environ.get("FAILS"):
    sys.exit(os.environ.get("SAYS") or 1)
if call == "api graphql":
    print(read("repo"))
elif call == "pr list":
    print(read("prs", "[]"))
elif call == "pr view":
    sys.stdout.write(read("body"))
elif call == "pr create":
    print("https://github.com/o/r/pull/6")
elif call == "repo sync" and read("upstream"):
    subprocess.run(["git", "-C", read("upstream"), "push", "-q", "origin", "main"], check=True)
