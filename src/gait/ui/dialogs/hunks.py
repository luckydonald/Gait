"""S09a hunk choices and S10 next-file prompts."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

from gait.core.conflicts.models import Choice
from gait.core.conflicts.parse import Hunk
from gait.core.conflicts.resolve import resolve_hunk
from gait.core.conflicts.session import ConflictFile
from gait.core.roles import Roles
from gait.ui.dialogs.picker import PickerDialog
from gait.ui.theme import BRANCH, MAIN
from gait.ui.widgets.chrome import BindingLabels, KeyFooter
from gait.ui.widgets.merge_text import resolution_preview
from gait.ui.widgets.select_list import SelectList


class HunkPicker(PickerDialog[Choice]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("1", "direct('main')", "pick directly", key_display="1–4/e"),
        Binding("2", "direct('branch')", show=False),
        Binding("3", "direct('main-first')", show=False),
        Binding("4", "direct('branch-first')", show=False),
        Binding("e", "direct('edited')", show=False),
        Binding("h", "syntax", "syntax"),
        Binding("enter", "choose", "apply", key_display="⏎"),
    ]

    def __init__(
        self, file: ConflictFile, hunk: Hunk, roles: Roles, current: Choice | None = None,
    ) -> None:
        options: list[tuple[Choice, Text]] = [
            ("main", Text(f"1) take {roles.main} ({roles.main_role})", style=MAIN)),
            ("branch", Text(f"2) take {roles.branch} (branch)", style=BRANCH)),
            ("main-first", Text(f"3) both, {roles.main} first")),
            ("branch-first", Text(f"4) both, {roles.branch} first")),
            ("edited", Text("e) edit lines in editor")),
        ]
        super().__init__(f"Resolve hunk {hunk.number} of {file.path}", options, current)
        self.file = file
        self.hunk = hunk
        self.highlight = True

    def compose(self) -> ComposeResult:
        frame = Vertical(classes="picker-frame hunk-picker")
        frame.border_title = self.heading
        with frame:
            yield SelectList(self.saved, id="picker-list")
            yield Static(" ── preview ──", classes="dim")
            yield Static(id="hunk-choice-preview")
        yield KeyFooter()

    def on_mount(self) -> None:
        super().on_mount()
        self.update_preview()

    def action_move(self, offset: int) -> None:
        super().action_move(offset)
        self.update_preview()

    def action_direct(self, choice: Choice) -> None:
        self.dismiss(choice)

    def action_syntax(self) -> None:
        self.highlight = not self.highlight
        self.update_preview()

    def update_preview(self) -> None:
        selected = self.listing.selected
        if selected is None:
            return
        mode = self.options[int(selected.key)][0]
        if mode == "edited":
            preview = Text(" Open this hunk in the configured editor.", style="dim")
        else:
            resolution = resolve_hunk(self.hunk, mode)
            preview = resolution_preview(self.file.path, self.hunk, resolution.lines, highlight=self.highlight)
        self.query_one("#hunk-choice-preview", Static).update(preview)


class BoundaryDialog(BindingLabels, ModalScreen[bool]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "confirm", "continue", key_display="⏎"),
        Binding("down,f7", "direction(1)", "next", key_display="↓/F7"),
        Binding("up,shift+f7", "direction(-1)", "previous", key_display="↑/⇧F7"),
        Binding("escape", "cancel", "cancel", key_display="esc"),
    ]

    def __init__(self, heading: str, message: str, direction: int, action: str) -> None:
        super().__init__(classes="gait-modal")
        self.heading = heading
        self.message = message
        self.direction = direction
        self.action_label = action

    def compose(self) -> ComposeResult:
        frame = Vertical(classes="picker-frame")
        frame.border_title = self.heading
        with frame:
            yield Static(self.message, markup=False)
        yield KeyFooter()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return action != "direction" or parameters == (self.direction,)

    def binding_label(self, action: str, default: str) -> str:
        return self.action_label if action == "confirm" or action.startswith("direction") else default

    def binding_display(self, action: str, default: str) -> str:
        if action == "confirm" or action.startswith("direction"):
            return "↓/F7/⏎" if self.direction == 1 else "↑/⇧F7/⏎"
        return default

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_direction(self, direction: int) -> None:
        if direction == self.direction:
            self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)
