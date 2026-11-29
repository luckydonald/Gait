"""S07 original commit or merge patch with file and hunk navigation."""

import re
from pathlib import Path
from typing import ClassVar

from rich.syntax import Syntax
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.widgets import Static

from gait.core.conflicts.review import Review
from gait.core.conflicts.session import ConflictSession
from gait.ui.screens.base import BACK
from gait.ui.screens.scrolling import ScrollScreen
from gait.ui.theme import DANGER, PASEO
from gait.ui.widgets.commit_text import detail_heading


class OriginalDiff(ScrollScreen):
    screen_id = "S07-conflict"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("left", "next_file(-1)", "prev/next file", key_display="←→"),
        Binding("right", "next_file(1)", "prev/next file", key_display="←→"),
        Binding("f7", "next_hunk(1)", "next/prev hunk", key_display="F7/⇧F7"),
        Binding("shift+f7", "next_hunk(-1)", "next/prev hunk", key_display="F7/⇧F7"),
        Binding("enter", "working", "open in diff viewer", key_display="⏎"),
        Binding("h", "syntax", "syntax"),
        BACK,
    ]

    def __init__(self, review: Review, session: ConflictSession | None, path: Path, patch: str) -> None:
        super().__init__()
        self.review = review
        self.session = session
        self.file_path: Path = path
        self.patch = patch
        self.highlight = True
        self.hunk_index = 0

    @property
    def paths(self) -> list[Path]:
        return [item.path for item in self.review.files]

    @property
    def hunks(self) -> list[int]:
        return [offset for offset, line in enumerate(self.patch.splitlines()) if re.match(r"^@@+ ", line)]

    def contents(self) -> ComposeResult:
        if self.review.details:
            heading, metadata = detail_heading(self.review.details)
            yield Static(heading)
            yield Static(metadata)
        elif self.session:
            state = self.session.state
            yield Static(f" Merge {state.branch} into {state.destination}", markup=False)
        yield Static(id="original-file")
        with VerticalScroll(id="viewport"):
            yield Static(self.render_code(), id="original-diff")

    def on_mount(self) -> None:
        self.run_worker(self.update_heading())

    async def update_heading(self) -> None:
        status = ""
        color = PASEO
        if self.session:
            conflict = self.file_path in await self.session.known_paths()
            if conflict:
                file = await self.session.file(self.file_path)
                color = DANGER if file.unmerged else PASEO
                status = f" ✗ {file.unresolved_hunks} hunks conflict" if file.unmerged else " ✓ resolved"
            else:
                status = " ✓ already in working tree"
        number = self.paths.index(self.file_path) + 1 if self.file_path in self.paths else 0
        heading = Text(f" ── {self.file_path}").append(status, style=color)
        heading.append(f"    file {number} / {len(self.paths)}")
        self.query_one("#original-file", Static).update(heading)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return action != "scroll_edge"

    def render_code(self) -> Syntax | Text:
        if self.highlight:
            return Syntax(self.patch, "diff", theme="ansi_dark", background_color="default")
        return Text(self.patch, no_wrap=True)

    async def action_next_file(self, direction: int, *, last: bool = False) -> None:
        paths = self.paths
        if self.file_path not in paths:
            return
        index = paths.index(self.file_path) + direction
        if not 0 <= index < len(paths):
            return
        self.file_path = paths[index]
        self.patch = await self.review.patch(self.file_path)
        await self.update_heading()
        self.query_one("#original-diff", Static).update(self.render_code())
        self.hunk_index = max(0, len(self.hunks) - 1) if last else 0
        self.call_after_refresh(self.scroll_hunk)

    async def action_next_hunk(self, direction: int) -> None:
        target = self.hunk_index + direction
        if not 0 <= target < len(self.hunks):
            await self.action_next_file(direction, last=direction < 0)
            return
        self.hunk_index = target
        self.scroll_hunk()

    def scroll_hunk(self) -> None:
        line = self.hunks[self.hunk_index] if self.hunks else 0
        self.viewport.scroll_to(y=line, animate=False, immediate=True)

    def action_syntax(self) -> None:
        self.highlight = not self.highlight
        self.query_one("#original-diff", Static).update(self.render_code())

    async def action_working(self) -> None:
        if self.session and self.file_path in await self.session.known_paths():
            from gait.ui.screens.hunks import HunkView

            self.gait.push_screen(HunkView(self.session, await self.session.file(self.file_path)))
            return
        self.reason("This file does not have any conflict hunks.")
