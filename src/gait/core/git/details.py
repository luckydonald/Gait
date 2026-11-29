"""Commit messages, changed paths and patches."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from gait.core.git.repo import Commit, Repository


@dataclass(frozen=True, slots=True)
class FileChange:
    path: Path
    added: int | None
    removed: int | None

    @property
    def summary(self) -> str:
        if self.added is None or self.removed is None:
            return "binary"
        return f"+{self.added} −{self.removed}"


@dataclass(frozen=True, slots=True)
class CommitDetails:
    commit: Commit
    body: str
    files: tuple[FileChange, ...]


async def commit_details(repo: Repository, commit: Commit) -> CommitDetails:
    body, changes = await asyncio.gather(
        repo.git.text("show", "--no-patch", "--format=%b", commit.sha, "--"),
        repo.git.text(
            "show", "--format=", "--numstat", "-z", "--no-renames", "--diff-merges=first-parent", commit.sha, "--"
        ),
    )
    return CommitDetails(commit, body.rstrip("\n"), parse_numstat(changes))


def parse_numstat(changes: str) -> tuple[FileChange, ...]:
    files: list[FileChange] = []
    for record in changes.split("\0"):
        if record:
            added, removed, path = record.split("\t", 2)
            files.append(FileChange(Path(path), None if added == "-" else int(added), None if removed == "-" else int(removed)))
    return tuple(files)


async def commit_patch(repo: Repository, sha: str, path: Path | None = None) -> str:
    resolved = await repo.resolve(sha)
    paths = () if path is None else (path.as_posix(),)
    return await repo.git.text(
        "--literal-pathspecs", "show", "--format=", "--no-ext-diff", "--no-color",
        "--diff-merges=first-parent", resolved, "--", *paths,
    )
