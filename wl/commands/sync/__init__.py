"""Local branch, sync, commit, and rewrite commands."""

from . import branch, fixup, graft, rebase, reset, sign, treeat, undo, up

COMMANDS = {
    "branch": branch,
    "up": up,
    "graft": graft,
    "fixup": fixup.FIXUP,
    "amend": fixup.AMEND,
    "squash": fixup.SQUASH,
    "rebase": rebase,
    "reset": reset,
    "sign": sign,
    "undo": undo,
    "treeat": treeat,
}
