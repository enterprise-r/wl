"""push: push to origin, with lease."""

import functools

from ... import git, workline
from ...plan import Plan, Refusal, Step

OPTS = {"--apply", "--upstream"}


def decide(w, opts):
    b = w.branch
    if w.remote == w.tip:
        return Plan(Step("-", lambda: git.save_lease(b), always=True))
    if not opts.upstream and (why := w.sign_first(w.remote)):
        return Refusal(why)
    act = functools.partial(workline.publish, b, w.remote, w.tip)
    if not w.remote or w.has_remote():
        return Plan(Step(f"{b} pushed", act, always=True))
    if refusal := w.lease_refusal():
        return Refusal(*refusal)
    return Plan(Step(f"{b} pushed", act, w.replaced), blocks=True)
