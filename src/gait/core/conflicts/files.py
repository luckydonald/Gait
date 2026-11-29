"""Lossless reads and writes of worktree files and their Git index stages."""

import os
import stat
import tempfile
from hashlib import sha256
from pathlib import Path

from gait.core.conflicts.models import FileImage, IndexEntry
from gait.core.git.repo import Repository
from gait.core.operation import OperationError


def file_target(repo: Repository, path: Path) -> Path:
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise OperationError(f"Invalid repository path: {path}.")
    target = repo.root / path
    if not target.parent.resolve().is_relative_to(repo.root):
        raise OperationError(f"{path} points outside the worktree.")
    return target


def read_image(path: Path) -> FileImage:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return FileImage(kind="missing")
    if stat.S_ISLNK(mode):
        return FileImage(kind="symlink", data=os.fsencode(os.readlink(path)))
    if not stat.S_ISREG(mode):
        raise OperationError(f"{path} is not a regular file.")
    return FileImage(kind="file", data=path.read_bytes(), permissions=stat.S_IMODE(mode))


def file_digest(repo: Repository, path: Path) -> str:
    """Fingerprint a worktree file the way `OperationState.pause_files` records it."""
    image = read_image(file_target(repo, path))
    return f"{image.kind}/{image.permissions}/{sha256(image.data).hexdigest()}"


def write_image(path: Path, image: FileImage) -> None:
    if image.kind == "missing":
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        pending = Path(handle.name)
        try:
            if image.kind == "symlink":
                handle.close()
                pending.unlink()
                pending.symlink_to(os.fsdecode(image.data))
            else:
                handle.write(image.data)
                handle.flush()
                os.fchmod(handle.fileno(), image.permissions)
                handle.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def text_content(image: FileImage) -> str | None:
    if image.kind != "file" or b"\0" in image.data:
        return None
    try:
        return image.data.decode("utf-8")
    except UnicodeDecodeError:
        return None


async def read_index(repo: Repository, path: Path) -> list[IndexEntry]:
    output = await repo.git.text("--literal-pathspecs", "ls-files", "--stage", "-z", "--", path.as_posix())
    entries: list[IndexEntry] = []
    for line in output.split("\0"):
        if line:
            metadata = line.partition("\t")[0].split()
            mode, sha, stage = metadata
            entries.append(IndexEntry(mode=mode, sha=sha, stage=int(stage)))
    return entries


async def restore_index(repo: Repository, path: Path, entries: list[IndexEntry]) -> None:
    oid = await repo.resolve("HEAD")
    name = path.as_posix()
    payload = f"0 {'0' * len(oid)}\t{name}\0"
    for entry in entries:
        payload += f"{entry.mode} {entry.sha} {entry.stage}\t{name}\0"
    await repo.git.run("update-index", "-z", "--index-info", input_data=payload.encode("utf-8", "surrogateescape"))


async def stage_image(repo: Repository, entry: IndexEntry | None) -> FileImage:
    if entry is None:
        return FileImage(kind="missing")
    if entry.mode == "160000":
        raise OperationError("Resolve this submodule path with Git.")
    data = (await repo.git.run("cat-file", "blob", entry.sha)).stdout
    if entry.mode == "120000":
        return FileImage(kind="symlink", data=data)
    return FileImage(kind="file", data=data, permissions=0o755 if entry.mode == "100755" else 0o644)
