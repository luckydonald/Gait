"""S32 dashboard actions with fixed number shortcuts."""

from dataclasses import dataclass
from typing import ClassVar

from rich.text import Text
from textual.binding import Binding, BindingType

from gait.ui.dialogs.picker import PickerDialog
from gait.ui.screens.repository_view import CheckoutRow


@dataclass(frozen=True, slots=True)
class ActionEntry:
    action: str
    key: str
    label: str
    number: str = ""
    unavailable: str = ""

    def row_text(self) -> Text:
        return Text(f"{self.number or ' '}  {self.key}) {self.label}", style="dim" if self.unavailable else "")


class ActionMenu(PickerDialog[ActionEntry]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape,a", "cancel", "close", key_display="esc/a"),
        *[Binding(key, f"shortcut({key!r})", show=False) for key in "123456rmbfFpxlwocA"],
    ]

    def __init__(self, checkout: CheckoutRow | None, main: str, *, operation_in_progress: bool) -> None:
        branch = checkout.branch if checkout else None
        remote = branch is not None and branch.remote
        busy = "Finish or abort the current operation first." if operation_in_progress else ""
        cleanup = (
            "Cleanup needs a local branch other than main."
            if branch is None or remote or branch.name == main else busy
        )
        entries = [
            ActionEntry(
                "rebase", "r", "rebase+ff into main", "1",
                "Rebase is unavailable on a remote branch." if remote else busy,
            ),
            ActionEntry("merge", "m", "merge into main", "2", busy),
            ActionEntry("base", "b", "base/base", "3", busy),
            ActionEntry("fetch", "F" if remote else "f", "fetch --all", "4"),
            ActionEntry("pull", "p", "pull", "5", busy),
            ActionEntry("cleanup", "x", "cleanup", "6", cleanup),
        ]
        if remote:
            entries.append(ActionEntry("fast-forward", "f", "fast-forward", unavailable=busy))
        entries.extend((
            ActionEntry("log", "l", "commits"),
            ActionEntry("worktrees", "w", "worktrees & workspaces"),
            ActionEntry("remotes", "o", "remotes"),
        ))
        if operation_in_progress:
            entries.extend((ActionEntry("resume", "c", "continue"), ActionEntry("abort", "A", "abort")))
        heading = f"Actions · {checkout.name}" if checkout else "Actions"
        super().__init__(heading, [(entry, entry.row_text()) for entry in entries])

    def action_shortcut(self, key: str) -> None:
        entry = next((entry for entry, _ in self.options if key in (entry.number, entry.key)), None)
        if entry is not None:
            self.dismiss(entry)
