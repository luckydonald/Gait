"""Resolve and start terminal or detached editors."""

import asyncio
import os
import shlex
import signal
import subprocess
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from shutil import which
from typing import Literal

from watchfiles import awatch  # pyright: ignore[reportUnknownVariableType]

from gait.core.git.repo import Repository
from gait.core.operation import OperationError

type EditorKind = Literal["terminal", "detached", "auto"]
TERMINAL = {"nano", "pico", "vi", "vim", "nvim", "view", "micro", "ne", "helix", "hx"}
DETACHED = {"code", "codium", "pycharm", "idea", "subl", "open", "xdg-open", "gedit", "kate"}


@dataclass(frozen=True, slots=True)
class Editor:
    args: tuple[str, ...]
    kind: EditorKind

    @property
    def name(self) -> str:
        return Path(self.args[0]).name

    def command(self, path: Path) -> list[str]:
        args = [value.replace("%f", str(path)) for value in self.args]
        if not any("%f" in value for value in self.args):
            args.append(str(path))
        return args


async def setting(repo: Repository, name: str) -> str:
    for key in (f"gait.editor.{name}", f"editor.{name}"):
        result = await repo.git.run("config", "--get", key, check=False)
        if result.returncode == 0:
            return result.text.strip()
    return ""


async def resolve_editor(repo: Repository) -> Editor:
    command = os.environ.get("VISUAL") or os.environ.get("EDITOR") or await setting(repo, "command")
    args = tuple(shlex.split(command or ("nano" if which("nano") else "vi")))
    if not args or which(args[0]) is None:
        raise OperationError("The configured editor executable was not found.")
    configured = await setting(repo, "kind")
    if configured in ("terminal", "detached"):
        return Editor(args, configured)
    if configured not in {"", "auto"}:
        raise OperationError("Set editor.kind to terminal, detached, or auto.")
    name = Path(args[0]).name
    kind: EditorKind = "auto"
    if name in TERMINAL or (name == "emacs" and "-nw" in args):
        kind = "terminal"
    elif name in DETACHED:
        kind = "detached"
    return Editor(args, kind)


def ignore_editor_signal(signum: int, frame: object) -> None:
    pass


def run_terminal(editor: Editor, path: Path, cwd: Path) -> int:
    previous = {sig: signal.signal(sig, ignore_editor_signal) for sig in (signal.SIGINT, signal.SIGQUIT)}
    try:
        return subprocess.run(editor.command(path), cwd=cwd, check=False).returncode
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


async def launch_detached(editor: Editor, path: Path, cwd: Path) -> None:
    process = await asyncio.create_subprocess_exec(
        *editor.command(path), cwd=cwd, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL, start_new_session=True,
    )
    try:
        async with asyncio.timeout(0.25):
            code = await process.wait()
    except TimeoutError:
        return
    if code:
        raise OperationError(f"{editor.name} exited with status {code}.")


async def watch_paths(*paths: Path) -> AsyncIterator[None]:
    parents = tuple(dict.fromkeys(path.parent for path in paths))
    async for _ in awatch(*parents, debounce=120, step=40, rust_timeout=300, yield_on_timeout=True, recursive=False):
        yield None
