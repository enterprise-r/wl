"""Command registry: eagerly loads all command subpackages at startup."""

from . import inspect, publish, sync

# In the order help lists them.
GROUPS = {
    "Work": sync.COMMANDS,
    "Publish": publish.COMMANDS,
    "Inspect": inspect.COMMANDS,
}
COMMANDS = {name: handler for group in GROUPS.values() for name, handler in group.items()}
