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
    selectable: bool = True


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
        return next((row for row in self.rows if row.selectable and row.key == self.saved.selection), None)

    @property
    def selected_index(self) -> int:
        return next((index for index, row in enumerate(self.rows) if row.key == self.saved.selection), 0)

    def set_rows(self, rows: list[Row]) -> None:
        self.rows = rows
        if self.selected is None:
            self.saved.selection = next((row.key for row in rows if row.selectable), None)
        self.redraw()
        if self.is_mounted:
            self.call_after_refresh(self.reveal_selection)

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
        self.call_after_refresh(self.restore_scroll)

    def restore_scroll(self) -> None:
        self.scroll_to(y=self.saved.scroll, animate=False, immediate=True)
        self.reveal_selection()

    def on_resize(self, event: events.Resize) -> None:
        self.redraw()
        self.call_after_refresh(self.reveal_selection)

    def reveal_selection(self) -> None:
        if self.selected is None:
            return
        viewport = self.scrollable_content_region.height
        if viewport <= 0:
            return
        index = self.selected_index
        top = self.scroll_offset.y
        if index < top:
            self.scroll_to(y=index, animate=False, immediate=True)
        elif index >= top + viewport:
            self.scroll_to(y=index - viewport + 1, animate=False, immediate=True)
        self.record_scroll()

    def record_scroll(self) -> None:
        self.saved.scroll = int(self.scroll_y)

    def go(self, index: int) -> None:
        if not self.rows:
            return
        index = max(0, min(index, len(self.rows) - 1))
        if not self.rows[index].selectable:
            choices = [position for position, row in enumerate(self.rows) if row.selectable]
            if not choices:
                return
            index = min(choices, key=lambda position: abs(position - index))
        self.saved.selection = self.rows[index].key
        self.redraw()
        self.reveal_selection()

    def move(self, offset: int) -> None:
        positions = [index for index, row in enumerate(self.rows) if row.selectable]
        if not positions:
            return
        current = positions.index(self.selected_index) if self.selected is not None else 0
        self.go(positions[max(0, min(len(positions) - 1, current + offset))])

    def page(self, direction: int) -> None:
        self.move(direction * max(1, self.scrollable_content_region.height - 1))
