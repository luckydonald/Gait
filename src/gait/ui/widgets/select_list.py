"""Keyboard-driven lists with stable selection identifiers."""

from dataclasses import dataclass

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static

from gait.core.state import ScreenState


@dataclass(frozen=True, slots=True)
class Row:
    key: str
    label: Text


class SelectList(VerticalScroll, can_focus=False):
    def __init__(self, state: ScreenState, *, id: str, active: bool = True) -> None:
        super().__init__(id=id)
        self.saved = state
        self.rows: list[Row] = []
        self.active = active

    def compose(self) -> ComposeResult:
        yield Static(classes="select-list-content")

    @property
    def selected(self) -> Row | None:
        return next((row for row in self.rows if row.key == self.saved.selection), None)

    @property
    def selected_index(self) -> int:
        return next((index for index, row in enumerate(self.rows) if row.key == self.saved.selection), 0)

    def set_rows(self, rows: list[Row]) -> None:
        self.rows = rows
        if self.selected is None:
            self.saved.selection = rows[0].key if rows else None
        self.redraw()

    def redraw(self) -> None:
        if not self.is_mounted:
            return
        width = self.scrollable_content_region.width or self.size.width
        content = Text(no_wrap=True, overflow="ellipsis")
        for index, row in enumerate(self.rows):
            if index:
                content.append("\n")
            selected = row.key == self.saved.selection and self.active
            line = Text(" • " if selected else "   ")
            line.append_text(row.label)
            if selected:
                line.pad_right(max(0, width - line.cell_len))
                line.stylize_before("on #005f87")
            content.append_text(line)
        self.query_one(Static).update(content)

    def on_mount(self) -> None:
        self.redraw()
        self.call_after_refresh(self.scroll_to, y=self.saved.scroll, animate=False, immediate=True)

    def on_resize(self, event: events.Resize) -> None:
        self.redraw()

    def record_scroll(self) -> None:
        self.saved.scroll = int(self.scroll_y)

    def go(self, index: int) -> None:
        if not self.rows:
            return
        index = max(0, min(index, len(self.rows) - 1))
        self.saved.selection = self.rows[index].key
        self.redraw()
        viewport = max(1, self.scrollable_content_region.height)
        if index < self.scroll_y:
            self.scroll_to(y=index, animate=False, immediate=True)
        if index >= self.scroll_y + viewport:
            self.scroll_to(y=index - viewport + 1, animate=False, immediate=True)
        self.record_scroll()

    def move(self, offset: int) -> None:
        self.go(self.selected_index + offset)

    def page(self, direction: int) -> None:
        self.move(direction * max(1, self.scrollable_content_region.height - 1))
