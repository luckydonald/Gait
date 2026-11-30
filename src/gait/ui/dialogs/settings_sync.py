"""Preview the AI tool settings sync and decide whether to commit with it."""

from typing import ClassVar

from rich.syntax import Syntax
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Static

from gait.core.settings_sync import SettingsChoice, SettingsReport
from gait.ui.theme import DANGER, PASEO
from gait.ui.widgets.chrome import KeyFooter


class SettingsSyncDialog(ModalScreen[SettingsChoice | None]):
    AUTO_FOCUS = ""
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("a", "choose('apply')", "apply sync"),
        Binding("s", "choose('skip')", "commit without sync"),
        Binding("up", "scroll(-1)", "scroll", key_display="↑↓"),
        Binding("down", "scroll(1)", "scroll", key_display="↑↓"),
        Binding("pageup", "page(-1)", "page", key_display="PgUp/PgDn"),
        Binding("pagedown", "page(1)", "page", key_display="PgUp/PgDn"),
        Binding("escape", "cancel", "cancel", key_display="esc"),
    ]

    def __init__(self, report: SettingsReport) -> None:
        super().__init__(classes="gait-modal")
        self.report = report

    def compose(self) -> ComposeResult:
        frame = Vertical(id="settings-sync-frame", classes="review-frame destructive" if self.report.lossy else "review-frame")
        frame.border_title = "Sync AI tool settings?"
        with frame:
            yield Static(self.summary(), id="settings-sync-summary", classes="review-summary")
            with VerticalScroll(id="settings-sync-scroll", classes="review-scroll"):
                if losses := self.report.losses():
                    yield Static(Text(losses + "\n", style=DANGER), id="settings-sync-losses")
                for file in self.report.files:
                    yield Static(Text(file.path if file.committed else f"{file.path} (ignored by Git)", style="bold"))
                    yield Static(Syntax(file.diff, "diff", theme="ansi_dark", background_color="default", word_wrap=True))
        yield KeyFooter()

    def summary(self) -> Text:
        count = len(self.report.files)
        text = Text(f"{count} {'file is' if count == 1 else 'files are'} out of sync.\n")
        if self.report.lossy:
            text.append("The sync drops or restores entries.", style=DANGER)
        else:
            text.append("Nothing gets lost.", style=PASEO)
        return text

    def action_choose(self, choice: SettingsChoice) -> None:
        self.dismiss(choice)

    def action_scroll(self, direction: int) -> None:
        self.query_one(VerticalScroll).scroll_relative(y=direction, animate=False, immediate=True)

    def action_page(self, direction: int) -> None:
        viewport = self.query_one(VerticalScroll)
        self.action_scroll(direction * max(1, viewport.scrollable_content_region.height - 1))

    def action_cancel(self) -> None:
        self.dismiss(None)
