"""Local branch, sync, commit, and rewrite commands."""

from . import branch, fixup, rebase, reset, sign, treeat, up

COMMANDS = {
    "branch": branch,
    "up": up,
    "fixup": fixup.FIXUP,
    "amend": fixup.AMEND,
    "squash": fixup.SQUASH,
    "rebase": rebase,
    "reset": reset,
    "sign": sign,
    "treeat": treeat,
}
