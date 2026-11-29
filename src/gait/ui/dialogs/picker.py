"""A modal keyboard picker for named operation inputs."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical
from textual.screen import ModalScreen

from gait.core.state import ScreenState
from gait.ui.widgets.chrome import KeyFooter
from gait.ui.widgets.select_list import Row, SelectList


class PickerDialog[T](ModalScreen[T | None]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("up", "move(-1)", "choose", key_display="↑↓"),
        Binding("down", "move(1)", "choose", key_display="↑↓"),
        Binding("enter", "choose", "select", key_display="⏎"),
        Binding("escape", "cancel", "cancel", key_display="esc"),
    ]

    def __init__(self, heading: str, options: list[tuple[T, Text]], current: T | None = None) -> None:
        super().__init__(classes="gait-modal")
        self.heading = heading
        self.options = options
        selected = next((str(index) for index, (value, _) in enumerate(options) if value == current), None)
        self.saved = ScreenState(selection=selected)

    def compose(self) -> ComposeResult:
        frame = Vertical(classes="picker-frame")
        frame.border_title = self.heading
        with frame:
            yield SelectList(self.saved, id="picker-list")
        yield KeyFooter()

    @property
    def listing(self) -> SelectList:
        return self.query_one(SelectList)

    def on_mount(self) -> None:
        self.listing.set_rows([Row(str(index), label) for index, (_, label) in enumerate(self.options)])

    def action_move(self, offset: int) -> None:
        self.listing.move(offset)

    def action_choose(self) -> None:
        if self.listing.selected:
            self.dismiss(self.options[int(self.listing.selected.key)][0])

    def action_cancel(self) -> None:
        self.dismiss(None)
