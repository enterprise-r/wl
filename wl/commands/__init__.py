"""Command registry: eagerly loads all command subpackages at startup."""

from . import inspect

# In the order help lists them.
GROUPS = {
    "Inspect": inspect.COMMANDS,
}
COMMANDS = {name: handler for group in GROUPS.values() for name, handler in group.items()}
