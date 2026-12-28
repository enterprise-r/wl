"""The modes: the environment variables wl reads, in the order of the Modes table of README.md."""

import os
from dataclasses import dataclass, fields


@dataclass(frozen=True)
class Modes:
    """Each mode's value in the environment, empty when unset. Its variable is its name in
    upper case."""

    apply: str = ""
    gh: str = ""
    local: str = ""
    branch: str = ""
    json: str = ""
    onto: str = ""
    bin: str = ""
    merge: str = ""
    review: str = ""
    remote: str = ""
    individual: str = ""
    wait: str = ""
    all: str = ""
    draft: str = ""
    upstream: str = ""
    gh_pr_user: str = ""

    @classmethod
    def read(cls):
        """The modes of this process's environment."""
        return cls(**{f.name: os.environ.get(f.name.upper(), "") for f in fields(cls)})

    def set(self):
        """The modes set, by variable, in table order."""
        return {f.name.upper(): v for f in fields(self) if (v := getattr(self, f.name))}
