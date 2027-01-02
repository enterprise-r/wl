"""undo: put back what the last command moved here; again, redo it."""

from ... import git, workline
from ...output import done, log_lines

OPTS = {"--apply"}
OWN_SLOT = True  # it saves what it leaves to undo once all of it moved


def run(opts):
    b, rc = ("main", None) if git.head_branch() == "main" else workline.current()
    if rc is not None:
        return rc
    tip, lease, slot_sha = git.refs_of(b)[b]
    if not slot_sha:
        print("-")
        return 0
    command, moved = git.slot(slot_sha)
    if "origin" in moved:
        if not workline.fetch("origin"):
            return 1
        if git.rev_parse(git.remote_ref(b)) != moved["origin"][1]:
            print(f"origin/{b} moved since {command}")
            return 1
    back = moved.get("tip", [tip])[0]
    if back == tip and "origin" not in moved:
        print("-")
        return 0
    _list("", tip, back)
    if "origin" in moved and moved["origin"][::-1] != [tip, back]:
        _list("origin ", *moved["origin"][::-1])
    if opts.apply:
        git.wipe(opts.bin)
        if not git.tracked_clean():
            print("dirty")
            return 1
        if not _apply(b, moved, tip, back, lease, slot_sha):
            return 1
    places = [b] * ("tip" in moved) + [f"origin/{b}"] * ("origin" in moved)
    note = ", pull request unchanged" if command == "ready" and "origin" in moved else ""
    done(f"{' and '.join(places)} back before {command}{note}", opts.apply)
    return 0


def _list(prefix, now, back):
    """Print the commits of now that undo takes out, then those of back it brings back, oldest
    first; None is no branch, of no commits over origin/main."""
    for word, a, b in (("out", back, now), ("back", now, back)):
        if b:
            log_lines(
                "--reverse", f"--format={prefix}{word} %h %s", b, "--not", a or git.ORIGIN_MAIN
            )


def _apply(b, moved, tip, back, lease, slot_sha):
    """Put back origin/<b>, the tip and the lease of b, as moved has them, then save what that
    leaves to undo. When one cannot be, put back those already moved. Returns False once said
    why it could not."""
    origin = moved.get("origin")
    if origin and not _put_origin(b, *origin):
        return False
    if back != tip and not git.do("reset", "--quiet", "--keep", back):
        print(f"{b} blocked")
        if origin:
            _put_origin(b, *origin[::-1])
        return False
    inverse = {"tip": [tip], "origin": (origin or [])[::-1], "lease": [lease]}
    again = {name: inverse[name] for name in moved}
    if "lease" not in moved:
        git.write_slot(b, "undo", again, slot_sha)
        return True
    if git.put_undo(b, moved["lease"][0], lease, again, slot_sha):
        return True
    print(f"lease of {b} not put back")
    if back != tip:
        git.attempt("reset", "--quiet", "--keep", tip)
    if origin:
        _put_origin(b, *origin[::-1])
    return False


def _put_origin(b, was, left):
    """Move origin/<b> from left to was, deleting it when was is None. Returns False once said
    why it could not."""
    if was:
        try:
            workline.need_push(git.push_lease(b, left, was))
        except git.Failed as e:  # what undo moved is still to put back
            print(e)
            return False
        if not left:
            git.attempt("branch", "--quiet", f"--set-upstream-to={git.remote_ref(b)}", b)
        return True
    _, refusal = git.unpush(b, left)
    if refusal:
        print(refusal)
        return False
    git.attempt("branch", "--quiet", "--unset-upstream", b)
    return True
