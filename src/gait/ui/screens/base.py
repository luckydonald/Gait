"""Chrome and shared keyboard behavior for navigable views."""

from typing import TYPE_CHECKING, ClassVar, cast

from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical
from textual.events import Resize, ScreenResume, ScreenSuspend
from textual.screen import ModalScreen, Screen

from gait.core.state import ScreenState
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner, TitleBar
from gait.ui.widgets.select_list import SelectList

if TYPE_CHECKING:
    from gait.ui.app import GaitApp

BACK = Binding("escape", "back", "back", key_display="esc")
SPLIT_VIEW = Binding("f11", "app.split_history", "split view", key_display="F11")
HELP = Binding("question_mark", "app.help", "help", key_display="?")
QUIT = Binding("q", "app.quit", "quit")


class GaitScreen(Screen[None]):
    screen_id: ClassVar[str] = ""
    narrow_history = False
    AUTO_FOCUS = ""

    @property
    def gait(self) -> GaitApp:
        return cast("GaitApp", self.app)  # pyright: ignore[reportUnknownMemberType]

    @property
    def saved(self) -> ScreenState:
        return self.gait.ui_state.screen(self.screen_id)

    def compose(self) -> ComposeResult:
        yield TitleBar(self.gait.title_context)
        with Vertical(id="screen-body"):
            yield from self.contents()
        yield ReasonBanner()
        yield KeyFooter()

    def contents(self) -> ComposeResult:
        return ()

    def clear_reason(self) -> None:
        self.query_one(ReasonBanner).clear()

    def on_screen_suspend(self, event: ScreenSuspend) -> None:
        self.save()
        if isinstance(self.gait.screen, ModalScreen):
            self.query_one(KeyFooter).visible = False

    def on_screen_resume(self, event: ScreenResume) -> None:
        if self.is_mounted:
            self.query_one(KeyFooter).visible = True
            self.gait.call_later(self.gait.sync_history_layout)

    def on_resize(self, event: Resize) -> None:
        if self.gait.screen is self:
            self.refresh_bindings()
            self.gait.call_later(self.gait.sync_history_layout)

    def save(self) -> None:
        for listing in self.query(SelectList):
            listing.record_scroll()
        self.gait.persist_ui()

    def reason(self, message: str) -> None:
        self.query_one(ReasonBanner).show_reason(message)

    def action_back(self) -> None:
        self.save()
        self.gait.pop_screen()


class ListScreen(GaitScreen):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("up", "move(-1)", "navigate", key_display="↑↓"),
        Binding("down", "move(1)", "navigate", key_display="↑↓"),
        Binding("pageup", "page(-1)", show=False),
        Binding("pagedown", "page(1)", show=False),
        Binding("home", "edge(0)", show=False),
        Binding("end", "edge(-1)", show=False),
    ]

    @property
    def listing(self) -> SelectList:
        return self.query_one(SelectList)

    async def action_move(self, offset: int) -> None:
        self.listing.move(offset)
        await self.selection_changed()

    async def action_page(self, direction: int) -> None:
        self.listing.page(direction)
        await self.selection_changed()

    async def action_edge(self, position: int) -> None:
        self.listing.go(position if position >= 0 else len(self.listing.rows) - 1)
        await self.selection_changed()

    async def selection_changed(self) -> None:
        self.gait.persist_ui()
        self.refresh_bindings()
