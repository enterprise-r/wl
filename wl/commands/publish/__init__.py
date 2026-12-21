"""Publishing and review commands."""

from . import checks, pr, push, ready

COMMANDS = {
    "push": push,
    "pr": pr,
    "ready": ready,
    "checks": checks,
}
