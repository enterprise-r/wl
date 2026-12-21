"""Landing and cleanup commands."""

from . import branches, close, prune

COMMANDS = {
    "close": close,
    "prune": prune,
    "branches": branches,
}
