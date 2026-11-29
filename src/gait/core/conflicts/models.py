"""Persisted resolution choices, file contents and Git index entries."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

type Choice = Literal["main", "branch", "main-first", "branch-first", "edited"]


class IndexEntry(BaseModel, frozen=True):
    mode: str
    sha: str
    stage: int


class FileImage(BaseModel, frozen=True):
    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")

    kind: Literal["file", "symlink", "missing"]
    data: bytes = b""
    permissions: int = 0o644


class HunkResolution(BaseModel, frozen=True):
    choice: Choice
    lines: tuple[str, ...] = ()


class FileRevision(BaseModel):
    image: FileImage
    index: list[IndexEntry]
    choices: dict[int, HunkResolution] = Field(default_factory=dict[int, HunkResolution])
    whole: Choice | None = None
    basis: FileImage | None = None


class ResolutionRecord(BaseModel):
    path: str
    initial: FileRevision
    current: FileRevision
    undo: list[FileRevision] = Field(default_factory=list[FileRevision])
