"""Three-line and overlapping-page scrolling for source and diff screens."""

from typing import ClassVar

from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll

from gait.ui.screens.base import GaitScreen


class ScrollScreen(GaitScreen):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("up", "scroll_lines(-3)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("down", "scroll_lines(3)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("pageup", "scroll_page(-1)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("pagedown", "scroll_page(1)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("g", "scroll_edge(False)", "top/bottom", key_display="g/G"),
        Binding("G", "scroll_edge(True)", "top/bottom", key_display="g/G"),
    ]

    @property
    def viewport(self) -> VerticalScroll:
        return self.query_one("#viewport", VerticalScroll)

    def on_mount(self) -> None:
        self.call_after_refresh(self.viewport.scroll_to, y=self.saved.scroll, animate=False, immediate=True)

    def save(self) -> None:
        self.saved.scroll = int(self.viewport.scroll_y)
        super().save()

    def action_scroll_lines(self, lines: int) -> None:
        self.viewport.scroll_relative(y=lines, animate=False, immediate=True)
        self.saved.scroll = int(self.viewport.scroll_y)

    def action_scroll_page(self, direction: int) -> None:
        self.action_scroll_lines(direction * max(1, self.viewport.scrollable_content_region.height - 1))

    def action_scroll_edge(self, bottom: bool) -> None:
        self.viewport.scroll_to(y=self.viewport.max_scroll_y if bottom else 0, animate=False, immediate=True)
        self.saved.scroll = int(self.viewport.scroll_y)
