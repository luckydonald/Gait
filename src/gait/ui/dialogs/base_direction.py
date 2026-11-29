"""S04 update direction with a confirmation after an earlier base merge."""

from typing import TYPE_CHECKING, ClassVar, cast

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

from gait.core.base_update import BaseDirection, BaseHistory
from gait.core.state import ScreenState
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.theme import BRANCH, MAIN, SHA
from gait.ui.widgets.chrome import KeyFooter
from gait.ui.widgets.select_list import Row, SelectList

if TYPE_CHECKING:
    from gait.ui.app import GaitApp


class BaseDirectionDialog(ModalScreen[BaseDirection | None]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("up", "move(-1)", "choose", key_display="↑↓"),
        Binding("down", "move(1)", "choose", key_display="↑↓"),
        Binding("enter", "choose", "continue to setup", key_display="⏎"),
        Binding("escape", "cancel", "cancel", key_display="esc"),
    ]

    def __init__(self, history: BaseHistory) -> None:
        super().__init__(classes="gait-modal")
        self.history = history
        self.state = ScreenState(selection=history.recommended)

    @property
    def gait(self) -> GaitApp:
        return cast("GaitApp", self.app)  # pyright: ignore[reportUnknownMemberType]

    def compose(self) -> ComposeResult:
        frame = Vertical(classes="picker-frame resume-frame")
        frame.border_title = self.history.shared.name
        with frame:
            yield Static(self.detection())
            yield SelectList(self.state, id="picker-list")
        yield KeyFooter()

    def detection(self) -> Text:
        history = self.history
        count = history.incoming
        text = Text().append(history.shared.name, style=BRANCH).append(" @ ").append(history.shared.sha[:7], style=SHA)
        text.append(f"   {count} {'commit' if count == 1 else 'commits'} not in ").append(history.local.name, style=MAIN)
        if history.fork:
            text.append("\nDetected fork from ").append(history.shared.name, style=BRANCH)
            text.append(" @ ").append(history.fork[:7], style=SHA)
        if merge := history.last_merge:
            text.append("\nDetected last ").append(history.shared.name, style=BRANCH).append(" merge into ")
            text.append(history.local.name, style=MAIN).append(" at ").append(merge.short, style=SHA)
            text.append(f" ({merge.date[5:]})")
        if not (history.fork or history.last_merge):
            text.append("\nNo prior base/base merge or shared first-parent commit detected.")
        return text.append("\n")

    def on_mount(self) -> None:
        history = self.history
        local, shared = history.local.name, history.shared.name
        merge = Text("Merge ").append(shared, style=BRANCH).append(" into ").append(local, style=MAIN)
        rebase = Text("Rebase ").append(local, style=MAIN).append(" onto ").append(shared, style=BRANCH)
        rows = [Row("merge", merge), Row("rebase", rebase)]
        for row in rows:
            if row.key == history.recommended:
                row.label.append("  (recommended)")
            else:
                row.label.stylize_before("dim")
        self.query_one(SelectList).set_rows(rows)

    def action_move(self, offset: int) -> None:
        self.query_one(SelectList).move(offset)

    def action_choose(self) -> None:
        if self.state.selection == "merge":
            self.dismiss("merge")
        elif merge := self.history.last_merge:
            local, shared = self.history.local.name, self.history.shared.name
            self.gait.push_screen(
                ConfirmDialog(
                    "Rebase after a base merge?",
                    f"{local} already merged {shared} in {merge.short}. A rebase will drop that merge and may repeat its conflicts.",
                    "Rebase", destructive=True,
                ),
                self.confirm_rebase,
            )
        else:
            self.dismiss("rebase")

    def confirm_rebase(self, accepted: bool | None) -> None:
        if accepted:
            self.dismiss("rebase")

    def action_cancel(self) -> None:
        self.dismiss(None)
