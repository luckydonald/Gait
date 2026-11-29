"""S09 and S10 live conflict hunk viewer and review."""

from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.events import Resize
from textual.widgets import Static

from gait.core.conflicts.models import Choice
from gait.core.conflicts.parse import Hunk
from gait.core.conflicts.session import ConflictFile, ConflictSession
from gait.ui.dialogs.hunks import BoundaryDialog, HunkPicker
from gait.ui.screens.base import BACK
from gait.ui.screens.scrolling import ScrollScreen
from gait.ui.theme import DANGER, OPERATION, PASEO
from gait.ui.widgets.chrome import BindingLabels
from gait.ui.widgets.merge_text import draw_merge


class HunkView(BindingLabels, ScrollScreen):
    screen_id = "S09"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("down,f7", "hunk(1)", "hunk", key_display="↑↓/F7/⇧F7"),
        Binding("up,shift+f7", "hunk(-1)", "hunk", key_display="↑↓/F7/⇧F7"),
        Binding("enter", "choose", "resolve…", key_display="⏎"),
        Binding("1", "take('main')", "main"),
        Binding("2", "take('branch')", "branch"),
        Binding("3", "take('main-first')", "both, main first"),
        Binding("4", "take('branch-first')", "both, branch first"),
        Binding("u", "undo", "undo"),
        Binding("e", "edit_hunk", "edit hunk"),
        Binding("A", "whole", "whole file…", key_display="A"),
        Binding("E", "edit_file", "edit whole file", key_display="E"),
        Binding("h", "syntax", "syntax"),
        BACK,
    ]

    def __init__(self, session: ConflictSession, file: ConflictFile) -> None:
        super().__init__()
        self.session = session
        self.file = file
        self.number = 1
        self.highlight = True
        self.positions: dict[int, int] = {}

    @property
    def selected(self) -> Hunk | None:
        return next((part for part in self.file.document.hunks if part.number == self.number), None)

    @property
    def is_resolved(self) -> bool:
        return self.number in self.file.record.current.choices and not self.file.externally_edited

    def contents(self) -> ComposeResult:
        yield Static(id="hunk-heading")
        with VerticalScroll(id="viewport"):
            yield Static(id="hunk-content")

    def on_mount(self) -> None:
        if self.saved.directory == str(self.file.path) and self.saved.selection:
            numbers = {str(hunk.number): hunk.number for hunk in self.file.document.hunks}
            self.number = numbers.get(self.saved.selection, 1)
        self.update_view()
        self.call_after_refresh(self.update_view, move=False)

    def on_resize(self, event: Resize) -> None:
        if self.is_mounted and self.query("#hunk-content"):
            self.update_view(move=False)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "undo":
            return bool(self.file.record.undo)
        if action == "take" and self.is_resolved:
            return False
        if action in {"choose", "take", "edit_hunk"}:
            return bool(self.selected)
        if action == "scroll_edge":
            return False
        return True

    def binding_display(self, action: str, default: str) -> str:
        return "PgUp/PgDn" if action.startswith("scroll_page") else default

    def binding_label(self, action: str, default: str) -> str:
        roles = self.session.roles
        labels = {
            "take('main')": roles.main,
            "take('branch')": roles.branch,
            "take('main-first')": f"both, {roles.main} first",
            "take('branch-first')": f"both, {roles.branch} first",
        }
        if action == "choose" and self.is_resolved:
            return "change resolved hunk"
        return labels.get(action, default)

    def update_view(self, *, move: bool = True) -> None:
        if not self.query("#hunk-heading"):
            return
        file = self.file
        headline = Text(f" {file.path} ")
        icon = "✓" if self.is_resolved or not file.unmerged else "✎" if file.externally_edited else "✗"
        headline.append(icon, style=PASEO if icon == "✓" else OPERATION if icon == "✎" else DANGER)
        hunks = file.document.hunks
        if hunks:
            status = f"hunk {self.number} of {len(hunks)}"
            status += " · resolved" if self.is_resolved else f" open · {file.applied_lines} applied"
            headline.append(" " * max(4, self.size.width - headline.cell_len - len(status) - 3))
            headline.append(status)
        self.query_one("#hunk-heading", Static).update(headline)
        drawing = draw_merge(file, self.session.roles, self.number, max(30, self.size.width - 1), self.highlight)
        content = drawing.text if drawing.text else Text(
            " Choose a whole-file resolution." if file.unmerged else " This path is resolved.",
            style="dim",
        )
        self.positions = drawing.positions
        self.query_one("#hunk-content", Static).update(content)
        self.saved.directory = str(self.file.path)
        self.saved.selection = str(self.number)
        self.refresh_bindings()
        if move:
            self.call_after_refresh(self.scroll_to_selected)

    def scroll_to_selected(self) -> None:
        if not self.query("#viewport"):
            return
        self.viewport.scroll_to(y=max(0, self.positions.get(self.number, 0) - 2), animate=False, immediate=True)

    async def action_hunk(self, direction: int) -> None:
        target = self.number + direction
        if any(part.number == target for part in self.file.document.hunks):
            self.number = target
            self.update_view()
            return
        paths = await self.session.known_paths()
        if self.file.path not in paths:
            paths = (*paths, self.file.path)
        ordered = sorted(paths)
        position = ordered.index(self.file.path) + direction
        if 0 <= position < len(ordered):
            path = ordered[position]
            label = "next" if direction > 0 else "previous"
            self.gait.push_screen(
                BoundaryDialog(f"Go to {label} file?", f" Open {path}.", direction, f"{label} file"),
                lambda accepted: self.change_file(path, direction, accepted),
            )
            return
        if direction < 0:
            return
        open_files = [file for file in await self.session.files() if file.unmerged]
        if open_files:
            count = sum(max(1, file.unresolved_hunks) for file in open_files)
            self.gait.push_screen(
                BoundaryDialog("Unresolved hunks", f" {count} unresolved hunk(s) remain. Go to the first?", 1, "go to unresolved hunk"),
                lambda accepted: self.change_file(open_files[0].path, 1, accepted, first_unresolved=True),
            )
        else:
            self.gait.push_screen(
                BoundaryDialog("Finish resolving?", " All files are resolved. Return to the conflict overview.", 1, "finish resolving"),
                self.gait.finish_resolving,
            )

    async def change_file(
        self, path: Path, direction: int, accepted: bool | None, *, first_unresolved: bool = False,
    ) -> None:
        if not accepted:
            return
        self.file = await self.session.file(path)
        hunks = self.file.document.hunks
        if first_unresolved:
            self.number = next((hunk.number for hunk in hunks if hunk.number not in self.file.record.current.choices), 1)
        elif direction < 0 and hunks:
            self.number = hunks[-1].number
        else:
            self.number = 1
        self.update_view()

    def action_choose(self) -> None:
        hunk = self.selected
        if hunk is not None:
            previous = self.file.record.current.choices.get(hunk.number)
            self.gait.push_screen(
                HunkPicker(self.file, hunk, self.session.roles, previous.choice if previous else "branch-first"),
                self.accept_choice,
            )

    async def accept_choice(self, choice: Choice | None) -> None:
        if choice:
            await self.action_take(choice)

    async def action_take(self, choice: Choice) -> None:
        if choice == "edited":
            await self.action_edit_hunk()
            return
        try:
            self.file = await self.session.take_hunk(self.file.path, self.number, choice)
        except (RuntimeError, OSError, ValueError) as error:
            self.reason(str(error))
            return
        self.update_view()

    async def action_undo(self) -> None:
        try:
            self.file = await self.session.undo(self.file.path)
        except (RuntimeError, OSError, ValueError) as error:
            self.reason(str(error))
            return
        self.update_view()

    async def action_whole(self) -> None:
        await self.gait.whole_file(self, self.session, self.file.path)

    async def action_edit_hunk(self) -> None:
        await self.gait.edit_conflict_hunk(self)

    async def action_edit_file(self) -> None:
        await self.gait.edit_repository_file(self, self.session.repo, self.file.path, self.session)

    async def reload_file(self) -> None:
        self.file = await self.session.file(self.file.path)
        self.update_view()

    def action_syntax(self) -> None:
        self.highlight = not self.highlight
        self.update_view(move=False)
