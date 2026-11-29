"""The local history and discovery of repositories Gait can open."""

import asyncio
import fcntl
import os
from collections.abc import Iterable
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError
from gait.core.state import atomic_write

HISTORY_LIMIT = 20
HISTORY_PATHS = TypeAdapter(list[Path])


def repository_history_path() -> Path:
    configured = os.environ.get("XDG_STATE_HOME")
    state_home = Path(configured) if configured else Path.home() / ".local" / "state"
    return state_home / "gait" / "repositories.json"


def read_repository_history() -> list[Path]:
    try:
        return HISTORY_PATHS.validate_json(repository_history_path().read_bytes())[:HISTORY_LIMIT]
    except (OSError, RuntimeError, ValidationError):
        return []


def resolved_path(path: Path) -> Path | None:
    try:
        return path.expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None


def remember_repository(primary: Path) -> None:
    try:
        path = repository_history_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            current = resolved_path(primary) or primary
            entries = dict.fromkeys((current, *(resolved_path(item) for item in read_repository_history())))
            history = [entry for entry in entries if entry is not None][:HISTORY_LIMIT]
            atomic_write(path, HISTORY_PATHS.dump_json(history, indent=2).decode() + "\n")
    except (OSError, RuntimeError, ValueError):
        return


async def repository_paths(current: Path, sources: Iterable[Path]) -> list[Path]:
    paths = dict.fromkeys(path for item in sources if (path := resolved_path(item)) is not None)
    slots = asyncio.Semaphore(8)

    async def primary(path: Path) -> Path | None:
        if path == current:
            return current
        try:
            async with slots:
                if not path.is_dir():
                    return None
                repo = await Repository.open(path)
                worktrees = await repo.worktrees()
                if worktrees and worktrees[0].path.is_dir():
                    return resolved_path(worktrees[0].path)
        except (CommandError, OSError, ValueError):
            return None
        return None

    found = await asyncio.gather(*(primary(path) for path in paths))
    return list(dict.fromkeys((current, *(path for path in found if path is not None))))
