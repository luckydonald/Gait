"""Exercise scrolling when list rows wrap."""

from html import unescape

from rich.text import Text
from textual.app import App, ComposeResult

from gait.core.state import ScreenState
from gait.ui.widgets.select_list import Row, SelectList


class SelectListApp(App[None]):
    CSS = """
    SelectList { height: 4; scrollbar-size: 0 1; }
    .select-list-content { height: auto; }
    """

    def compose(self) -> ComposeResult:
        yield SelectList(ScreenState(selection="last"), id="rows")


async def test_select_list_reveals_wrapped_rows() -> None:
    app = SelectListApp()
    async with app.run_test(size=(20, 8)) as pilot:
        listing = app.query_one(SelectList)
        listing.set_rows([Row("first", Text("First")), Row("last", Text("Last row"))])
        await pilot.pause()
        assert not listing.show_vertical_scrollbar

        listing.set_rows([
            Row("first", Text("First row wraps across more than four lines at this terminal width")),
            Row("heading", Text("This heading also wraps"), selectable=False),
            Row("last", Text("Last row")),
        ])
        await pilot.pause()
        assert listing.show_vertical_scrollbar
        assert listing.scroll_offset.y > listing.selected_index
        assert "Last row" in unescape(app.export_screenshot()).replace("\xa0", " ")

        listing.move(-1)
        await pilot.pause()
        assert listing.selected is not None and listing.selected.key == "first"
        assert listing.scroll_offset.y == 0
        assert "First row wraps" in unescape(app.export_screenshot()).replace("\xa0", " ")
