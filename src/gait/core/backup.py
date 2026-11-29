"""Create a backup tag for a commit using the checkout's helper when available."""

import asyncio
from collections.abc import Callable
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import CodeType
from typing import cast

from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError

type BackupFunction = Callable[[str, Path], str]


class BackupError(RuntimeError):
    pass


class BackupScriptLoader(SourceFileLoader):
    def get_code(self, fullname: str) -> CodeType:
        path = self.get_filename(fullname)
        return compile(self.get_data(path), path, "exec", dont_inherit=True)


def load_helper(path: Path) -> BackupFunction | None:
    if not path.is_file():
        return None
    name = "gait_checkout_tag_backup"
    spec = spec_from_file_location(name, path, loader=BackupScriptLoader(name, str(path)))
    if spec is None or spec.loader is None:
        return None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    candidate: object = getattr(module, "create_backup_tag", None)
    return cast(BackupFunction, candidate) if callable(candidate) else None


async def create_backup_tag(repo: Repository, ref: str = "HEAD") -> str:
    sha = await repo.resolve(ref)
    tag = f"bak/{sha}"
    helper = await asyncio.to_thread(load_helper, repo.root / "scripts" / "tag_backup.py")
    if helper is not None:
        returned = await asyncio.to_thread(helper, sha, repo.root)
        if returned != tag or await repo.resolve(f"refs/tags/{tag}") != sha:
            raise BackupError(f"The checkout backup helper did not produce {tag} at {sha}.")
        return tag

    result = await repo.git.run("tag", "--no-sign", tag, sha, check=False)
    if not result.returncode:
        return tag
    try:
        existing = await repo.resolve(f"refs/tags/{tag}")
    except CommandError:
        raise CommandError(result) from None
    if existing != sha:
        raise CommandError(result)
    return tag
