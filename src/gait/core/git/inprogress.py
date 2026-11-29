"""Detect operations started directly with Git in this worktree."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from gait.core.git.repo import Repository

type GitOperationKind = Literal["rebase", "merge", "cherry-pick", "revert"]


@dataclass(frozen=True, slots=True)
class GitOperation:
    kind: GitOperationKind
    unmerged: tuple[Path, ...]


async def detect_operation(repo: Repository) -> GitOperation | None:
    markers: tuple[tuple[GitOperationKind, tuple[str, ...]], ...] = (
        ("rebase", ("rebase-merge", "rebase-apply/rebasing")),
        ("merge", ("MERGE_HEAD",)),
        ("cherry-pick", ("CHERRY_PICK_HEAD",)),
        ("revert", ("REVERT_HEAD",)),
    )
    for kind, paths in markers:
        if any((repo.git_dir / name).exists() for name in paths):
            return GitOperation(kind, (await repo.status()).unmerged)
    todo = repo.git_dir / "sequencer" / "todo"
    if todo.is_file():
        first = todo.read_text(encoding="utf-8").partition(" ")[0]
        if first in {"pick", "revert"}:
            return GitOperation("cherry-pick" if first == "pick" else "revert", (await repo.status()).unmerged)
    return None
