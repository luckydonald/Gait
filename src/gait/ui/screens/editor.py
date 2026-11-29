"""Watch detached edits and return the edited file to its caller."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.widgets import Static

from gait.core.editing.editor import Editor, launch_detached, watch_paths
from gait.core.editing.excerpt import Excerpt, Scratch
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.screens.base import GaitScreen
from gait.ui.theme import OPERATION, PASEO


@dataclass(slots=True)
class EditJob:
    repo_root: Path
    path: Path
    heading: str
    accept: Callable[[], Awaitable[None]]
    discard: Callable[[], None]
    scratch: Scratch | None = None
    excerpt: Excerpt | None = None
    message: bool = False


class EditorWatch(GaitScreen):
    screen_id = "S12"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "done", "done, apply & clean up excerpt", key_display="⏎"),
        Binding("r", "reopen", "reopen editor"),
        Binding("x,escape", "discard_changes", "discard edits…", key_display="x/esc"),
        Binding("C", "continue_mode", "switch to continue mode", key_display="C"),
        Binding("v", "preview_file", "view editor file"),
    ]

    def __init__(self, editor: Editor, job: EditJob) -> None:
        super().__init__()
        self.editor = editor
        self.job = job
        self.previous: bytes | None = None
        self.saves = 0
        self.leave = False
        self.interrupted = float("-inf")

    def contents(self) -> ComposeResult:
        yield Static(id="edit-watch", markup=False)

    def on_mount(self) -> None:
        self.previous = self.job.path.read_bytes()
        self.refresh_status()
        self.run_worker(self.monitor(), group="external-editor", exclusive=True)

    async def monitor(self) -> None:
        job = self.job
        targets = (job.path, job.excerpt.source) if job.excerpt else (job.path,)
        async for _ in watch_paths(*targets):
            try:
                if job.excerpt:
                    changed = job.excerpt.sync()
                    self.saves = job.excerpt.saves
                else:
                    content = job.path.read_bytes()
                    changed = content != self.previous
                    if changed:
                        self.saves += 1
                        self.previous = content
                if changed:
                    self.refresh_status()
            except (OSError, RuntimeError, ValueError) as error:
                if self.query("#edit-watch"):
                    self.reason(str(error))

    def refresh_status(self) -> None:
        if not self.query("#edit-watch"):
            return
        job = self.job
        excerpt = job.excerpt
        label = "commit msg" if job.message else "excerpt" if excerpt else "file"
        text = Text(f" {job.heading}\n\n   editor   {self.editor.name}  (watching file for changes)\n   {label:<10}")
        text.append(display_editor_path(job.path), style="bold")
        if job.scratch and job.scratch.links:
            text.append("\n   links    " + "\n            ".join(display_editor_path(link) for link in job.scratch.links))
        text.append(f"\n\n   ● {'synced' if self.saves else 'watching'}   {self.saves} save(s)", style=PASEO)
        if excerpt:
            text.append("\n   conflict markers left in excerpt: ")
            text.append(str(excerpt.markers) if excerpt.markers else "none", style=OPERATION if excerpt.markers else PASEO)
        self.query_one("#edit-watch", Static).update(text)

    async def action_done(self) -> None:
        try:
            if self.job.excerpt:
                self.job.excerpt.sync()
            await self.job.accept()
        except (OSError, RuntimeError, ValueError) as error:
            self.reason(str(error))
            return
        self.gait.pop_screen()
        if self.leave:
            self.gait.leave_for_continue()

    async def action_continue_mode(self) -> None:
        self.leave = True
        await self.action_done()
        self.leave = False

    async def action_reopen(self) -> None:
        try:
            await launch_detached(self.editor, self.job.path, self.job.repo_root)
        except (OSError, RuntimeError) as error:
            self.reason(str(error))

    def action_discard_changes(self) -> None:
        self.gait.push_screen(
            ConfirmDialog("Discard editor changes?", "Restore the contents from before the editor opened?", "Discard", destructive=True),
            self.discard_answer,
        )

    def discard_answer(self, accepted: bool | None) -> None:
        if not accepted:
            return
        try:
            self.job.discard()
        except (OSError, RuntimeError) as error:
            self.reason(str(error))
            return
        self.gait.pop_screen()

    def action_preview_file(self) -> None:
        self.gait.push_screen(EditorPreview(self.job.path, self.job.path.read_text(encoding="utf-8"), self.job.message))

    def interrupt(self) -> None:
        now = monotonic()
        if now - self.interrupted <= 1:
            self.gait.run_worker(self.action_continue_mode(), group="editor-exit", exclusive=True)
        else:
            self.interrupted = now
            self.reason("press ^C again within 1 s to quit Gait")


class EditorPreview(GaitScreen):
    screen_id = "S12a"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape,ctrl+x", "back", "return to editor session", key_display="esc/^X"),
    ]

    def __init__(self, path: Path, content: str, message: bool) -> None:
        super().__init__()
        self.file_path = path
        self.content = content
        self.message = message

    def contents(self) -> ComposeResult:
        yield Static(f" {'Commit message' if self.message else 'Excerpt'}   {display_editor_path(self.file_path)}", markup=False)
        with VerticalScroll(id="viewport"):
            yield Static(self.content, markup=False)


def display_editor_path(path: Path) -> str:
    home = Path.home()
    return str(Path("~") / path.relative_to(home)) if path.is_relative_to(home) else str(path)
