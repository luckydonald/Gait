"""Persistent operation data and per-screen preferences."""

import os
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from gait.core.git.repo import Repository

type OperationKind = Literal["rebase", "merge", "cherry-pick", "patch", "revert"]


class OperationState(BaseModel):
    kind: OperationKind
    worktree: Path
    branch: str
    destination: str
    commits: list[str] = Field(default_factory=list)
    index: int = 0
    phase: str = "setup"
    adopted: bool = False
    version: Literal[1] = 1


class ScreenState(BaseModel):
    selection: str | None = None
    pane: str = "left"
    multi_select: list[str] = Field(default_factory=list)
    scroll: int = 0
    filter: str = ""
    expanded: list[str] = Field(default_factory=list)
    browser_mode: str = "tree"
    directory: str = ""


class UiState(BaseModel):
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
        self.editor_directory = repo.git_dir / ".gait" / "tmp"

    def load_operation(self) -> OperationState | None:
        return load_model(self.operation_path, OperationState)

    def save_operation(self, state: OperationState) -> None:
        atomic_write(self.operation_path, state.model_dump_json(indent=2) + "\n")

    def clear_operation(self) -> None:
        self.operation_path.unlink(missing_ok=True)

    def load_ui(self) -> UiState:
        return load_model(self.ui_path, UiState) or UiState()

    def save_ui(self, state: UiState) -> None:
        atomic_write(self.ui_path, state.model_dump_json(indent=2) + "\n")
