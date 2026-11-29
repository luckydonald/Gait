"""S30 local directory completion with a separate submit shortcut."""

from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from gait.core.state import ScreenState
from gait.ui.widgets.chrome import KeyFooter
from gait.ui.widgets.select_list import Row, SelectList


def suggestions(raw: str, cwd: Path) -> list[Path]:
    if "://" in raw or raw.startswith("git@"):
        return []
    try:
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = cwd / path
        parent, prefix = (path, "") if not raw or raw.endswith("/") else (path.parent, path.name)
        return sorted((item for item in parent.iterdir() if item.name.startswith(prefix) and item.is_dir()), key=lambda item: item.name.casefold())[:20]
    except (OSError, RuntimeError):
        return []


class PathPicker(ModalScreen[str | None]):
    AUTO_FOCUS = "#repository-path"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("tab", "complete", "complete", key_display="tab", priority=True),
        Binding("up", "move(-1)", "choose", key_display="↑↓", priority=True),
        Binding("down", "move(1)", "choose", key_display="↑↓", priority=True),
        Binding("enter", "take", "take", key_display="⏎", priority=True),
        Binding("shift+enter,ctrl+enter,super+enter", "submit_path", "submit", key_display="⇧⏎", priority=True),
        Binding("escape", "cancel", "cancel", key_display="esc"),
    ]

    def __init__(self, cwd: Path, initial: str = "", *, local_only: bool = False) -> None:
        super().__init__(classes="gait-modal")
        self.cwd = cwd
        self.initial = initial
        self.local_only = local_only
        self.saved = ScreenState()

    def compose(self) -> ComposeResult:
        frame = Vertical(classes="picker-frame resume-frame")
        frame.border_title = "Choose local repository path" if self.local_only else "Choose repository path or URL"
        with frame:
            placeholder = "Local Git checkout" if self.local_only else "Local path or Git URL"
            yield Input(value=self.initial, id="repository-path", placeholder=placeholder)
            yield SelectList(self.saved, id="picker-list")
            yield Static("", id="path-message", markup=False)
        yield KeyFooter()

    @property
    def field(self) -> Input:
        return self.query_one(Input)

    @property
    def listing(self) -> SelectList:
        return self.query_one(SelectList)

    def on_mount(self) -> None:
        self.update_matches()
        self.field.cursor_position = len(self.field.value)

    def on_input_changed(self, event: Input.Changed) -> None:
        self.update_matches()

    def update_matches(self) -> None:
        paths = suggestions(self.field.value, self.cwd)
        self.listing.set_rows([Row(str(path), Text(f"{path.name}/")) for path in paths])

    def action_move(self, offset: int) -> None:
        self.listing.move(offset)

    def action_take(self) -> None:
        if row := self.listing.selected:
            raw = self.field.value
            parent = raw if raw.endswith("/") else raw.rpartition("/")[0] + ("/" if "/" in raw else "")
            self.field.value = parent + Path(row.key).name + "/"
            self.field.cursor_position = len(self.field.value)

    def action_complete(self) -> None:
        self.action_take()

    def action_submit_path(self) -> None:
        raw = self.field.value.strip()
        if not raw:
            prompt = "Enter a local Git checkout path." if self.local_only else "Enter a repository path or URL."
            self.query_one("#path-message", Static).update(prompt)
            return
        if "://" not in raw and not raw.startswith("git@"):
            try:
                raw = str(self.cwd / Path(raw).expanduser())
            except RuntimeError as error:
                self.query_one("#path-message", Static).update(str(error))
                return
        self.dismiss(raw)

    def action_cancel(self) -> None:
        self.dismiss(None)
