"""What a command decides: a refusal, or the steps to take."""

from collections.abc import Callable
from dataclasses import dataclass


class Refusal:
    """Why a command does nothing, in lines, after those of listing. wl exits 1."""

    def __init__(self, *lines, listing=()):
        self.lines, self.listing = lines, listing


@dataclass(frozen=True)
class Step:
    """One thing to do, said as done, or as (dry-run) without --apply; "" says nothing."""

    done: str
    # Does it, or raises git.Failed. Gives the lines to print before done, as they come, or
    # None.
    act: Callable | None = None
    # Gives the lines to list before done without --apply.
    preview: Callable | None = None
    # Done without --apply too.
    always: bool = False


class Plan:
    """The steps to take, in order, after the lines of listing; none is nothing to do. One that
    blocks exits 1 without --apply, as work cannot go on before it."""

    def __init__(self, *steps, listing=(), blocks=False):
        self.steps, self.listing, self.blocks = steps, listing, blocks
