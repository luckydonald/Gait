"""Persistent operation data and per-screen preferences."""

import fcntl
import os
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from gait.core.conflicts.models import ResolutionRecord
from gait.core.git.repo import Repository

type OperationKind = Literal["rebase", "merge", "cherry-pick", "patch", "revert"]
type OperationPhase = Literal["setup", "ready", "applying", "conflict", "committing", "paused", "finishing", "completed"]
type ConflictMode = Literal["direct", "continue"]


class OperationBusy(RuntimeError):
    pass


class CommitEdit(BaseModel):
    message: str | None = None
    author_name: str | None = None
    author_email: str | None = None
    author_date: str | None = None
    committer_name: str | None = None
    committer_email: str | None = None
    committer_date: str | None = None


class DestinationAutostash(BaseModel):
    path: Path
    sha: str = ""
    restoring: bool = False
    warning: str = ""

    @property
    def notice(self) -> str:
        return self.warning or "Restored the destination autostash."


class OperationState(BaseModel):
    kind: OperationKind
    operation_id: str = ""
    worktree: Path
    branch: str
    destination: str
    commits: list[str] = Field(default_factory=list)
    index: int = 0
    phase: OperationPhase = "setup"
    mode: ConflictMode = "direct"
    adopted: bool = False
    source_ref: str = ""
    destination_ref: str = ""
    source_head: str = ""
    destination_head: str = ""
    checkout_ref: str = ""
    backup: str = ""
    temporary: bool = False
    fast_forward_destination: bool = True
    destination_moved: bool = False
    autostash: DestinationAutostash | None = None
    step_head: str = ""
    step_tree: str = ""
    result_head: str = ""
    edits: dict[str, CommitEdit] = Field(default_factory=dict)
    prompt_notes: dict[str, dict[str, int]] = Field(default_factory=dict)
    manual_conflicts: list[str] = Field(default_factory=list)
    settings_synced: dict[str, list[str]] = Field(default_factory=dict)
    settings_review: str = ""
    settings_skipped: str = ""
    memory_markers: dict[str, list[str]] = Field(default_factory=dict)
    memory_review: str = ""
    memory_confirmed: str = ""
    trailers_removed: dict[str, list[str]] = Field(default_factory=dict)
    trailer_review: str = ""
    trailer_confirmed: str = ""
    trailer_remove_all: bool = False
    last_error: str = ""
    replayed: dict[str, str] = Field(default_factory=dict)
    paused_at: str = ""
    pause_files: dict[str, str] = Field(default_factory=dict)
    draft_step: str = ""
    draft_digest: str = ""
    patch_source: Path | None = None
    patch_paths: list[Path] = Field(default_factory=list[Path])
    push_remote: str = ""
    push_ref: str = ""
    ask_to_push: bool = False
    resolutions: dict[str, ResolutionRecord] = Field(default_factory=dict)
    version: Literal[1] = 1


class ScreenState(BaseModel):
    selection: str | None = None
    multi_select: list[str] = Field(default_factory=list)
    scroll: int = 0
    filter: str = ""
    expanded: list[str] = Field(default_factory=list)
    browser_mode: str = "tree"
    directory: str = ""


class UiState(BaseModel):
    conflict_mode: ConflictMode = "direct"
    recent_repositories: list[Path] = Field(default_factory=list[Path])
    screens: dict[str, ScreenState] = Field(default_factory=dict)
    version: Literal[1] = 1

    def screen(self, screen_id: str) -> ScreenState:
        return self.screens.setdefault(screen_id, ScreenState())


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        pending = Path(file.name)
        try:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def load_model[Model: BaseModel](path: Path, model: type[Model]) -> Model | None:
    try:
        return model.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return None


class StateStore:
    def __init__(self, repo: Repository) -> None:
        self.directory = repo.common_dir / ".gait"
        self.operation_path = self.directory / "state.json"
        self.ui_path = self.directory / "ui.json"
        self.message_path = self.directory / "commit-msg.txt"
        self.handoff_path = self.directory / "continue.md"
        self.lock_path = self.directory / "operation.lock"
        self.editor_directory = repo.git_dir / ".gait" / "tmp"

    @contextmanager
    def operation_lock(self) -> Generator[None]:
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OperationBusy("Another Gait process is using this repository's operation.") from None
            yield

    def load_operation(self) -> OperationState | None:
        return load_model(self.operation_path, OperationState)

    def save_operation(self, state: OperationState) -> None:
        atomic_write(self.operation_path, state.model_dump_json(indent=2) + "\n")

    def clear_operation(self) -> None:
        self.operation_path.unlink(missing_ok=True)
        self.message_path.unlink(missing_ok=True)
        self.handoff_path.unlink(missing_ok=True)

    def load_ui(self) -> UiState:
        return load_model(self.ui_path, UiState) or UiState()

    def save_ui(self, state: UiState) -> None:
        atomic_write(self.ui_path, state.model_dump_json(indent=2) + "\n")
