"""S27 keyboard reference."""

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Static

from gait.ui.widgets.chrome import KeyFooter


class HelpDialog(ModalScreen[None]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape,question_mark", "close", "close", key_display="esc")
    ]

    def __init__(self, main: str = "main side", branch: str = "branch side") -> None:
        super().__init__(classes="gait-modal")
        self.main = main
        self.branch = branch

    def compose(self) -> ComposeResult:
        frame = VerticalScroll(id="help-frame")
        frame.border_title = "Keys"
        with frame:
            yield Static(
                "global       ?  help     esc  back     q  quit\n"
                "main screen  ←→ / tab / ⇧tab  navigate panes\n"
                "             ⏎  open    F11  toggle single pane / split view\n"
                "             ← / esc from worktrees  repositories\n"
                "             a  actions    1–6 or letter in the menu\n"
                "             o  remotes    ↓ incoming / ↑ outgoing\n"
                "lists        ↑↓  3 lines   PgUp/PgDn page   End follow\n"
                "             ␣  select    /  filter    tab  mode\n"
                "diff viewer  ↑↓ / F7 / ⇧F7   next / previous hunk\n"
                f"             ⏎  resolve…   1 {self.main}   2 {self.branch}\n"
                f"             3  both, {self.main} first   4  both, {self.branch} first\n"
                "             e  edit hunk   E  edit whole file   A  whole file\n"
                "             u  undo   h  syntax highlighting\n"
                "conflict     n  continue operation    C  continue mode\n"
                "             e  commit message        A  abort\n"
                "progress     ␣  pause    C  pause + continue mode\n"
                "path picker  tab  complete   ⏎  take   ⇧⏎  submit",
                markup=False,
            )
        yield KeyFooter()

    def action_close(self) -> None:
        self.dismiss()
