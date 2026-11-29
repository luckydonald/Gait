"""The commit details, changed files, and diff panes of the dashboard."""

from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Static

from gait.core.file_tree import file_tree_rows
from gait.core.git.details import CommitDetails
from gait.core.state import ScreenState
from gait.ui.widgets.commit_text import detail_body, detail_heading, patch_text
from gait.ui.widgets.select_list import Row, SelectList


class DrillTextPane(Vertical):
    def __init__(self, title: str, *, id: str) -> None:
        super().__init__(id=id, classes="dashboard-pane")
        self.title = title

    def compose(self) -> ComposeResult:
        yield Static(f" {self.title}", classes="pane-heading drill-heading", markup=False)
        with VerticalScroll(classes="drill-scroll", can_focus=False):
            yield Static(classes="drill-content", markup=False)

    @property
    def viewport(self) -> VerticalScroll:
        return self.query_one(VerticalScroll)

    def show_details(self, details: CommitDetails) -> None:
        heading, metadata = detail_heading(details)
        content = Text.assemble(heading, "\n", metadata, detail_body(details, compact=True))
        self.query_one(".drill-content", Static).update(content)

    def show_patch(self, path: Path, patch: str, *, syntax: bool) -> None:
        self.query_one(".drill-heading", Static).update(f" {self.title} · {path.name}")
        self.query_one(".drill-content", Static).update(patch_text(patch, syntax=syntax, wrap=True))

    def clear_content(self) -> None:
        self.query_one(".drill-heading", Static).update(f" {self.title}")
        self.query_one(".drill-content", Static).update("")

    def scroll_lines(self, lines: int) -> None:
        self.viewport.scroll_relative(y=lines, animate=False, immediate=True)

    def scroll_page(self, direction: int) -> None:
        self.scroll_lines(direction * max(1, self.viewport.scrollable_content_region.height - 1))

    def scroll_edge(self, *, end: bool = False) -> None:
        self.viewport.scroll_to(y=self.viewport.max_scroll_y if end else 0, animate=False, immediate=True)


class DrillFilesPane(Vertical):
    def __init__(self, state: ScreenState) -> None:
        super().__init__(id="dashboard-files-pane", classes="dashboard-pane")
        self.saved = state

    def compose(self) -> ComposeResult:
        yield Static(" Changed files", classes="pane-heading")
        yield SelectList(self.saved, id="dashboard-files", active=False)

    @property
    def listing(self) -> SelectList:
        return self.query_one(SelectList)

    def show_files(self, details: CommitDetails) -> None:
        rows = [
            Row(
                row.path.as_posix() if row.path else f"dir:{index}",
                Text("  " * row.depth + row.label, style="" if row.path else "dim"),
                selectable=row.path is not None,
            )
            for index, row in enumerate(file_tree_rows(change.path for change in details.files))
        ]
        self.listing.set_rows(rows)
