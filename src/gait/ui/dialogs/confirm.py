"""S29 confirmation dialog with Cancel selected by default."""

from typing import ClassVar

from rich.cells import cell_len
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

from gait.ui.widgets.chrome import BindingLabels, KeyFooter


class ConfirmDialog(BindingLabels, ModalScreen[bool]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("left", "select(True)", "choose", key_display="←→/tab/⇧tab"),
        Binding("right", "select(False)", "choose", key_display="←→/tab/⇧tab"),
        Binding("tab,shift+tab", "cycle_choice", "choose", key_display="←→/tab/⇧tab"),
        Binding("enter,space", "confirm", "Cancel", key_display="⏎/␣"),
        Binding("escape", "cancel", "Cancel", key_display="esc"),
    ]

    def __init__(self, title: str, message: str, action: str, *, destructive: bool = False) -> None:
        super().__init__(classes="gait-modal")
        self.heading = title
        self.message = message
        self.action_text = action
        self.destructive = destructive
        self.affirmative = False

    def compose(self) -> ComposeResult:
        frame = Vertical(id="confirm-frame", classes="destructive" if self.destructive else "")
        frame.border_title = self.heading
        with frame:
            yield Static(self.message, id="confirm-message", markup=False)
            yield Static(self.buttons(), id="confirm-buttons")
        yield KeyFooter()

    def buttons(self) -> Text:
        lines = [Text(justify="center") for _ in range(3)]
        for text, selected, color in (
            (self.action_text, self.affirmative, "#af0000" if self.destructive else "#005f87"),
            ("Cancel", not self.affirmative, "#008700"),
        ):
            if lines[0]:
                for line in lines:
                    line.append("    ")
            label = f" {'●' if selected else ' '} {text} "
            width = cell_len(label)
            upper, lower, rule, side = ("┏┓", "┗┛", "━", "┃") if selected else ("╭╮", "╰╯", "─", "│")
            edge_color = "#ff5f5f" if color == "#af0000" else color
            lines[0].append(upper[0] + rule * width + upper[1], style=edge_color)
            lines[1].append(side, style=edge_color)
            lines[1].append(label, style=f"bold white on {color}" if selected else edge_color)
            lines[1].append(side, style=edge_color)
            lines[2].append(lower[0] + rule * width + lower[1], style=edge_color)
        return Text("\n", justify="center").join(lines)

    def binding_label(self, action: str, default: str) -> str:
        return self.action_text if action == "confirm" and self.affirmative else default

    def action_select(self, affirmative: bool) -> None:
        self.affirmative = affirmative
        self.query_one("#confirm-buttons", Static).update(self.buttons())
        self.refresh_bindings()

    def action_cycle_choice(self) -> None:
        self.action_select(not self.affirmative)

    def action_confirm(self) -> None:
        self.dismiss(self.affirmative)

    def action_cancel(self) -> None:
        self.dismiss(False)
