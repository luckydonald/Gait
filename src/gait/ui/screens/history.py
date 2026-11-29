"""S01a commit list, detail and read-only file browser."""

from datetime import datetime
from pathlib import Path
from typing import ClassVar

from rich.syntax import Syntax
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.widgets import Input, Static

from gait.core.git.details import CommitDetails, commit_details, commit_patch
from gait.core.git.repo import Commit
from gait.core.state import ScreenState
from gait.ui.screens.base import BACK, GaitScreen, ListScreen
from gait.ui.screens.dashboard import column, commit_label
from gait.ui.theme import MAIN, SHA
from gait.ui.widgets.select_list import Row, SelectList


class CommitList(ListScreen):
    screen_id = "S01a"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "open", "commit details", key_display="⏎"),
        Binding("slash", "filter", "filter", key_display="/"),
        BACK,
    ]

    def __init__(self, ref: str, commits: list[Commit], selected: str | None = None) -> None:
        super().__init__()
        self.ref = ref
        self.commits = commits
        self.initial_selection = selected

    @property
    def saved(self) -> ScreenState:
        return self.gait.ui_state.screen(f"{self.screen_id}:{self.ref}")

    def contents(self) -> ComposeResult:
        heading = Text(" Commits on ")
        heading.append(self.ref.removeprefix("refs/heads/").removeprefix("refs/remotes/"), style=MAIN)
        yield Static(heading, classes="pane-heading")
        field = Input(value=self.saved.filter, placeholder="Filter commits", id="commit-filter")
        field.display = bool(self.saved.filter)
        yield field
        yield SelectList(self.saved, id="commit-rows")

    def on_mount(self) -> None:
        if self.initial_selection:
            self.saved.selection = self.initial_selection
        self.apply_filter(self.saved.filter)

    def apply_filter(self, query: str) -> None:
        self.saved.filter = query
        needle = query.casefold()
        self.listing.set_rows([
            Row(commit.sha, commit_label(commit, full=True))
            for commit in self.commits
            if needle in f"{commit.sha} {commit.author} {commit.subject}".casefold()
        ])

    def action_filter(self) -> None:
        field = self.query_one(Input)
        field.display = True
        field.focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        self.apply_filter(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.set_focus(None)
        self.gait.persist_ui()

    def action_back(self) -> None:
        field = self.query_one(Input)
        if field.has_focus:
            self.set_focus(None)
            field.display = bool(field.value)
            return
        super().action_back()

    async def action_open(self) -> None:
        if self.listing.selected is None:
            self.reason("No commit matches the current filter.")
            return
        chosen = next(commit for commit in self.commits if commit.sha == self.listing.selected.key)
        details = await commit_details(self.gait.view.repo, chosen)
        self.gait.push_screen(CommitReview(details))


def detail_heading(details: CommitDetails) -> tuple[Text, Text]:
    commit = details.commit
    heading = Text(f" {commit.sha[:8]}  ", style=SHA)
    heading.append(commit.subject, style="bold white")
    when = datetime.fromisoformat(commit.authored_at).strftime("%Y-%m-%d %H:%M %z")
    parents = ", ".join(parent[:7] for parent in commit.parents)
    metadata = Text(f" {commit.author} · {when}" + (f" · parent {parents}" if parents else ""), style="dim")
    return heading, metadata


class CommitReview(GaitScreen):
    screen_id = "S01a-detail"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "files", "changed files", key_display="⏎"),
        Binding("d", "diff", "whole diff"),
        BACK,
    ]

    def __init__(self, details: CommitDetails) -> None:
        super().__init__()
        self.details = details

    def contents(self) -> ComposeResult:
        heading, metadata = detail_heading(self.details)
        yield Static(heading)
        yield Static(metadata)
        with VerticalScroll(classes="history-content"):
            text = Text()
            if self.details.body:
                text.append(f"\n   {self.details.body}\n")
            for file in self.details.files:
                text.append("\n   ")
                text.append_text(column(file.path.as_posix(), 32))
                text.append(file.summary)
            yield Static(text)

    def action_files(self) -> None:
        self.gait.push_screen(CommitFiles(self.details))

    async def action_diff(self) -> None:
        await self.gait.show_patch(self.details)


class CommitFiles(ListScreen):
    screen_id = "S08-commit"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "open", "open in diff viewer", key_display="⏎"),
        BACK,
    ]

    def __init__(self, details: CommitDetails) -> None:
        super().__init__()
        self.details = details

    def contents(self) -> ComposeResult:
        yield Static(f" [commit {self.details.commit.short}]  main checkout\n", markup=False)
        yield SelectList(self.saved, id="commit-files")

    def on_mount(self) -> None:
        rows: list[Row] = []
        for file in self.details.files:
            text = column(file.path.as_posix(), 34)
            text.append(file.summary)
            rows.append(Row(file.path.as_posix(), text))
        self.listing.set_rows(rows)

    async def action_open(self) -> None:
        if self.listing.selected:
            await self.gait.show_patch(self.details, Path(self.listing.selected.key))


class PatchView(GaitScreen):
    screen_id = "S07"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("up", "scroll_lines(-3)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("down", "scroll_lines(3)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("pageup", "scroll_page(-1)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("pagedown", "scroll_page(1)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("left", "file(-1)", "prev/next file", key_display="←→"),
        Binding("right", "file(1)", "prev/next file", key_display="←→"),
        Binding("home", "edge(False)", show=False),
        Binding("end", "edge(True)", show=False),
        Binding("h", "syntax", "syntax"),
        BACK,
    ]

    def __init__(self, details: CommitDetails, patch: str, path: Path | None) -> None:
        super().__init__()
        self.details = details
        self.patch = patch
        self.file_path: Path | None = path
        self.syntax = True

    @property
    def viewport(self) -> VerticalScroll:
        return self.query_one("#patch-scroll", VerticalScroll)

    def contents(self) -> ComposeResult:
        heading, metadata = detail_heading(self.details)
        yield Static(heading)
        yield Static(metadata)
        with VerticalScroll(id="patch-scroll"):
            yield Static(self.render_patch(), markup=False, id="patch-content")

    def on_mount(self) -> None:
        self.call_after_refresh(self.viewport.scroll_to, y=self.saved.scroll, animate=False)

    def save(self) -> None:
        self.saved.scroll = int(self.viewport.scroll_y)
        super().save()

    def render_patch(self) -> Syntax | Text:
        if self.syntax:
            return Syntax(self.patch, "diff", theme="ansi_dark", background_color="default")
        return Text(self.patch, no_wrap=True)

    def action_scroll_lines(self, lines: int) -> None:
        self.viewport.scroll_relative(y=lines, animate=False, immediate=True)
        self.save()

    def action_scroll_page(self, direction: int) -> None:
        self.action_scroll_lines(direction * max(1, self.viewport.scrollable_content_region.height - 1))

    def action_edge(self, end: bool) -> None:
        self.viewport.scroll_to(y=self.viewport.max_scroll_y if end else 0, animate=False, immediate=True)
        self.save()

    def action_syntax(self) -> None:
        self.syntax = not self.syntax
        self.query_one("#patch-content", Static).update(self.render_patch())

    async def action_file(self, direction: int) -> None:
        paths = [file.path for file in self.details.files]
        if not paths:
            return
        start = paths.index(self.file_path) if self.file_path in paths else (-1 if direction > 0 else 0)
        self.file_path = paths[(start + direction) % len(paths)]
        self.patch = await commit_patch(self.gait.view.repo, self.details.commit.sha, self.file_path)
        self.query_one("#patch-content", Static).update(self.render_patch())
        self.action_edge(False)
