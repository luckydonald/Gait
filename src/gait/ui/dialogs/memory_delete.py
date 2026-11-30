"""Confirm memory deletions which the original change did not contain."""

from typing import ClassVar

from rich.syntax import Syntax
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Static

from gait.core.memory_markers import MemoryReview
from gait.ui.theme import DANGER
from gait.ui.widgets.chrome import KeyFooter


class MemoryDeleteDialog(ModalScreen[bool]):
    AUTO_FOCUS = ""
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("a", "choose(True)", "add markers and commit"),
        Binding("up", "scroll(-1)", "scroll", key_display="↑↓"),
        Binding("down", "scroll(1)", "scroll", key_display="↑↓"),
        Binding("pageup", "page(-1)", "page", key_display="PgUp/PgDn"),
        Binding("pagedown", "page(1)", "page", key_display="PgUp/PgDn"),
        Binding("escape", "choose(False)", "cancel", key_display="esc"),
    ]

    def __init__(self, review: MemoryReview) -> None:
        super().__init__(classes="gait-modal")
        self.review = review

    def compose(self) -> ComposeResult:
        frame = Vertical(id="memory-delete-frame", classes="review-frame destructive")
        frame.border_title = "Delete memories?"
        with frame:
            yield Static(self.summary(), classes="review-summary")
            with VerticalScroll(classes="review-scroll"):
                yield Static(Text(self.markers() + "\n", style=DANGER), id="memory-delete-markers")
                yield Static(Syntax(self.review.diff, "diff", theme="ansi_dark", background_color="default", word_wrap=True))
        yield KeyFooter()

    def summary(self) -> Text:
        count = sum(len(item.paths) for item in self.review.markers)
        text = Text(f"This commit deletes {count} memory {'file' if count == 1 else 'files'}.\n")
        text.append("The original change kept " + ("it." if count == 1 else "them."), style=DANGER)
        return text

    def markers(self) -> str:
        return "\n".join("\n".join((item.marker, *(f"  {path}" for path in item.paths))) for item in self.review.markers)

    def action_choose(self, confirmed: bool) -> None:
        self.dismiss(confirmed)

    def action_scroll(self, direction: int) -> None:
        self.query_one(VerticalScroll).scroll_relative(y=direction, animate=False, immediate=True)

    def action_page(self, direction: int) -> None:
        viewport = self.query_one(VerticalScroll)
        self.action_scroll(direction * max(1, viewport.scrollable_content_region.height - 1))
