"""Keyboard-driven lists with stable selection identifiers."""

from dataclasses import dataclass

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.visual import visualize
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
        content = Text(no_wrap=True, overflow="ellipsis")
        for index, row in enumerate(self.rows):
            if index:
                content.append("\n")
            content.append_text(self.row_text(row))
        self.query_one(Static).update(content)

    def row_text(self, row: Row) -> Text:
        selected = row.selectable and row.key == self.saved.selection
        line = Text(" • " if selected else "   ")
        start = len(line)
        line.append_text(row.label)
        end = len(line.plain.rstrip())
        if selected and end > start:
            line.stylize_before("on #005f87" if self.active else "on #444444", start, end)
        return line

    def on_mount(self) -> None:
        self.redraw()
        self.call_after_refresh(self.restore_scroll)
        self.watch(self, "show_vertical_scrollbar", self.scrollbar_changed, init=False)

    def scrollbar_changed(self) -> None:
        self.call_after_refresh(self.reveal_selection)

    def restore_scroll(self) -> None:
        self.scroll_to(y=self.saved.scroll, animate=False, immediate=True)
        self.reveal_selection()

    def on_resize(self, event: events.Resize) -> None:
        self.call_after_refresh(self.reveal_selection)

    def reveal_selection(self) -> None:
        selected = self.selected
        viewport = self.scrollable_content_region.height
        if selected is None or viewport <= 0:
            return
        content = self.query_one(Static)
        width = content.content_region.width
        if width <= 0:
            return
        index = self.selected_index
        rules = content.styles.get_rules()
        first = sum(
            visualize(content, self.row_text(row)).get_height(rules, width)
            for row in self.rows[:index]
        )
        height = visualize(content, self.row_text(selected)).get_height(rules, width)
        top = self.scroll_offset.y
        if first < top or height > viewport:
            self.scroll_to(y=first, animate=False, immediate=True)
        elif first + height > top + viewport:
            self.scroll_to(y=first + height - viewport, animate=False, immediate=True)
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
