"""Command registry."""

from . import inspect, land, publish, sync

# In the order help lists them.
GROUPS = {
    "Work": sync.COMMANDS,
    "Publish": publish.COMMANDS,
    "Land": land.COMMANDS,
    "Inspect": inspect.COMMANDS,
}
COMMANDS = {name: handler for group in GROUPS.values() for name, handler in group.items()}
READ_ONLY = frozenset(inspect.COMMANDS) | {"checks", "branches"}
