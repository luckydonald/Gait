"""Offer to remove the lines for which the commit message hook rejected a commit."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Static

from gait.core.commit_trailers import TrailerChoice, TrailerReview
from gait.ui.theme import DANGER
from gait.ui.widgets.chrome import KeyFooter


class TrailerRemoveDialog(ModalScreen[TrailerChoice | None]):
    AUTO_FOCUS = ""
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("r", "choose('remove')", "remove and commit"),
        Binding("a", "choose('remove-all')", "remove from all further commits"),
        Binding("up", "scroll(-1)", "scroll", key_display="↑↓"),
        Binding("down", "scroll(1)", "scroll", key_display="↑↓"),
        Binding("pageup", "page(-1)", "page", key_display="PgUp/PgDn"),
        Binding("pagedown", "page(1)", "page", key_display="PgUp/PgDn"),
        Binding("escape", "cancel", "cancel", key_display="esc"),
    ]

    def __init__(self, review: TrailerReview) -> None:
        super().__init__(classes="gait-modal")
        self.review = review

    def compose(self) -> ComposeResult:
        frame = Vertical(id="trailer-remove-frame", classes="review-frame destructive")
        frame.border_title = "Remove trailer lines?"
        with frame:
            yield Static(self.summary(), classes="review-summary")
            with VerticalScroll(classes="review-scroll"):
                removed = "".join(f"- {line}\n" for line in self.review.removed)
                yield Static(Text(removed, style=DANGER), id="trailer-remove-lines")
                yield Static(Text("The message without them:", style="bold"))
                yield Static(Text(self.review.message), id="trailer-remove-message")
        yield KeyFooter()

    def summary(self) -> Text:
        count = len(self.review.removed)
        text = Text("The commit message hook rejects this message.\n")
        text.append(f"Gait can remove {count} {'line' if count == 1 else 'lines'}.", style=DANGER)
        return text

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return parameters != ("remove-all",) or self.review.more

    def action_choose(self, choice: TrailerChoice) -> None:
        self.dismiss(choice)

    def action_scroll(self, direction: int) -> None:
        self.query_one(VerticalScroll).scroll_relative(y=direction, animate=False, immediate=True)

    def action_page(self, direction: int) -> None:
        viewport = self.query_one(VerticalScroll)
        self.action_scroll(direction * max(1, viewport.scrollable_content_region.height - 1))

    def action_cancel(self) -> None:
        self.dismiss(None)
