"""Local branch, sync, and rewrite commands."""

from . import branch, rebase, reset, sign, treeat, up

COMMANDS = {
    "branch": branch,
    "up": up,
    "rebase": rebase,
    "reset": reset,
    "sign": sign,
    "treeat": treeat,
}
