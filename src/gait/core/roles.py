"""Map Git's index sides to the operation's destination and incoming branch."""

from dataclasses import dataclass
from enum import IntEnum


class GitStage(IntEnum):
    BASE = 1
    MAIN = 2
    BRANCH = 3


@dataclass(frozen=True, slots=True)
class Roles:
    main: str
    branch: str
    main_role: str = "main"

    def label(self, stage: GitStage) -> str:
        if stage == GitStage.MAIN:
            return f"{self.main} ({self.main_role})"
        if stage == GitStage.BRANCH:
            return f"{self.branch} (branch)"
        return "base"
