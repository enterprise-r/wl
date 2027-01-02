"""Runs a command that decides: reads the snapshot, then takes its steps, or says them."""

from . import snapshot
from .output import done
from .plan import Refusal


def run(handler, opts):
    """Run handler, the module of a command, and return its exit code."""
    return _finish(_decide(handler, opts), opts.apply)


def _decide(handler, opts):
    if hasattr(handler, "unfit") and (why := handler.unfit(opts)):
        return Refusal(why)
    seen, decision = snapshot.read(opts.local)
    return decision or handler.decide(seen, opts)


def _finish(decision, apply):
    _say(decision.listing)
    if isinstance(decision, Refusal):
        _say(decision.lines)
        return 1
    if not decision.steps:
        print("-")
    for step in decision.steps:
        acts = apply or step.always
        take = step.act if acts else step.preview
        _say((take and take()) or ())
        if step.done:
            done(step.done, acts)
    return 1 if decision.blocks and not apply else 0


def _say(lines):
    for line in lines:
        print(line, flush=True)
