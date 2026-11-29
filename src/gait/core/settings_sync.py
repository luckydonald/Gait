"""Sync the AI tool settings of repositories built on luckydonald/base before Gait commits.

The checkout's own script decides which files are settings and what changes in them.
Gait imports it from there, and a script which is missing, outdated or broken only produces a warning.
"""

import contextlib
import importlib
import importlib.util
import inspect
import io
import sys
from collections.abc import Generator
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from types import ModuleType
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.state import OperationState

BASE_REF = "refs/remotes/base/base"
SYNC_LIBRARY = Path("scripts/°base/ai/settings/°settings_lib")
API_VERSION = 1

type SettingsChoice = Literal["apply", "skip"]


class SettingsFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: str
    diff: str
    committed: bool
    removed: tuple[str, ...]
    restored: tuple[str, ...]


class SettingsReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    files: tuple[SettingsFile, ...]

    @property
    def lossy(self) -> bool:
        return any(file.removed or file.restored for file in self.files)

    @property
    def committed_paths(self) -> tuple[str, ...]:
        return tuple(file.path for file in self.files if file.committed)

    @property
    def digest(self) -> str:
        return sha256(self.model_dump_json().encode("utf-8", errors="surrogatepass")).hexdigest()

    def losses(self) -> str:
        lines: list[str] = []
        for file in self.files:
            if not (file.removed or file.restored):
                continue
            lines.append(file.path if file.committed else f"{file.path} (ignored by Git)")
            lines.extend(f"  dropped:  {entry}" for entry in file.removed)
            lines.extend(f"  restored: {entry}" for entry in file.restored)
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class SettingsSync:
    report: SettingsReport = SettingsReport(files=())
    warning: str = ""


class SettingsReview(OperationError):
    """The sync would lose or bring back content, so the user has to decide."""

    def __init__(self, report: SettingsReport) -> None:
        super().__init__(
            "Syncing the AI tool settings would drop or restore entries. Review them before committing.\n" + report.losses()
        )
        self.report = report


@contextlib.contextmanager
def load_library(directory: Path) -> Generator[ModuleType]:
    """Import the sync package of one checkout and forget it again.

    Every repository, and every replayed commit, can carry a different version.
    """
    name = f"gait_settings_lib_{uuid4().hex}"
    write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # A `__pycache__` would dirty checkouts which don't ignore it.
    try:
        importlib.invalidate_caches()
        spec = importlib.util.spec_from_file_location(
            name, directory / "__init__.py", submodule_search_locations=[str(directory)],
        )
        if spec is None or spec.loader is None:
            raise OperationError(f"{directory} is not a Python package.")
        package = importlib.util.module_from_spec(spec)
        sys.modules[name] = package
        spec.loader.exec_module(package)
        yield importlib.import_module(f"{name}.api")
    finally:
        for loaded in [module for module in sys.modules if module == name or module.startswith(f"{name}.")]:
            del sys.modules[loaded]
        sys.dont_write_bytecode = write_bytecode


def call_library(root: Path, *, apply: bool) -> SettingsReport:
    # The working directory belongs to the whole process, so this stays synchronous and restores it.
    with contextlib.chdir(root), contextlib.redirect_stdout(io.StringIO()), load_library(root / SYNC_LIBRARY) as api:
        version: object = getattr(api, "API_VERSION", None)
        if version != API_VERSION:
            raise OperationError(f"Gait needs version {API_VERSION} of the script's API, this checkout has {version!r}.")
        function: object = getattr(api, "sync", None)
        if not callable(function):
            raise OperationError("The script's API has no sync function.")
        inspect.signature(function).bind(root, apply=apply)
        result: object = function(root, apply=apply)
    return SettingsReport.model_validate(result)


async def sync_settings(repo: Repository, *, apply: bool) -> SettingsSync:
    """Preview or apply the settings sync for the staged changes. Other repositories get an empty result."""
    try:
        library = repo.root / SYNC_LIBRARY
        if not library.is_dir():
            return SettingsSync()
        base = await repo.git.run("show-ref", "--verify", "--quiet", BASE_REF, check=False)
        if base.returncode:
            return SettingsSync()
        if not (library / "api.py").is_file():
            return SettingsSync(warning="Gait could not sync the settings: this checkout's script is too old. Update base/base.")
        return SettingsSync(call_library(repo.root, apply=apply))
    except (Exception, SystemExit) as error:
        return SettingsSync(warning=f"Gait could not sync the settings: {type(error).__name__}: {error}")


async def settle_settings(repo: Repository, state: OperationState, sha: str, choice: SettingsChoice | None) -> str:
    """Sync the settings before committing step `sha`. Returns a warning to show if that commit then fails.

    Raises `SettingsReview` unless nothing gets lost or `choice` answers the review of exactly this result.
    """
    preview = await sync_settings(repo, apply=False)
    if not preview.report.files:
        return preview.warning
    if preview.report.lossy:
        if choice is None or state.settings_review != preview.report.digest:
            state.settings_review = preview.report.digest
            raise SettingsReview(preview.report)
        if choice == "skip":
            return ""
    applied = await sync_settings(repo, apply=True)
    if paths := applied.report.committed_paths:
        state.settings_synced[sha] = sorted({*state.settings_synced.get(sha, []), *paths})
    return applied.warning
