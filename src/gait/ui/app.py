"""Gait's Textual application and startup chrome."""

from pathlib import Path
from shutil import which
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import Static

from gait.ui.theme import PASEO


class GaitApp(App[None]):
    CSS_PATH = "gait.tcss"
    TITLE = "Gait"
    BINDINGS: ClassVar[list[BindingType]] = [Binding("q", "quit", "quit")]

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.checkout = path.resolve()

    def compose(self) -> ComposeResult:
        title = Text(" Gait", style="bold")
        title.append("  ")
        display = self.checkout
        if display.is_relative_to(Path.home()):
            display = Path("~") / display.relative_to(Path.home())
        title.append(str(display), style="not bold")
        if which("paseo"):
            title.append("  paseo ✓", style=f"not bold {PASEO}")
        yield Static(title, id="title-bar")
        yield Static(id="screen-body")
        footer = Text(" ")
        footer.append("q)", style="reverse")
        footer.append(" quit")
        yield Static(footer, id="key-footer")
