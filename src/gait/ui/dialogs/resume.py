"""S19 saved-operation prompt."""

from typing import Literal

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Static

from gait.core.state import OperationState
from gait.output.continue_text import describe
from gait.ui.dialogs.picker import PickerDialog
from gait.ui.widgets.chrome import KeyFooter
from gait.ui.widgets.select_list import SelectList

type ResumeAction = Literal["resolve", "check", "abort", "ignore"]


class ResumeDialog(PickerDialog[ResumeAction]):
    def __init__(self, state: OperationState, changed: list[str]) -> None:
        options: list[tuple[ResumeAction, Text]] = [
            ("resolve", Text("Resume in interactive resolver")),
            ("check", Text("Run continue check now")),
            ("abort", Text("Abort operation (restore bak tag)" if state.backup else "Abort operation")),
            ("ignore", Text("Ignore for now")),
        ]
        super().__init__("Resumable operation found", options, "resolve")
        self.operation = state
        self.changed = changed

    def compose(self) -> ComposeResult:
        frame = Vertical(classes="picker-frame resume-frame")
        frame.border_title = self.heading
        with frame:
            state = self.operation
            text = Text(" " + state.kind.capitalize() + describe(state)[len(state.kind):] + "\n")
            if state.paused_at:
                when = state.paused_at.replace("T", " ")[:16]
                text.append(f" paused  {when} via continue mode\n", style="dim")
            if self.changed:
                text.append(" files changed since pause: " + ", ".join(self.changed) + "\n", style="yellow")
            yield Static(text)
            yield SelectList(self.saved, id="picker-list")
        yield KeyFooter()
