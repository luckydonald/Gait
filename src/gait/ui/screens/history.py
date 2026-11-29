"""S01a commit list, detail and read-only file browser."""

from pathlib import Path
from typing import ClassVar

from rich.syntax import Syntax
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.widgets import Input, Static

from gait.core.conflicts.review import Review
from gait.core.git.details import CommitDetails, commit_patch
from gait.core.git.repo import Commit, Repository
from gait.core.git.runner import CommandError
from gait.core.state import ScreenState
from gait.ui.screens.base import BACK, SPLIT_VIEW, GaitScreen, ListScreen
from gait.ui.screens.browser import FileBrowser
from gait.ui.screens.scrolling import ScrollScreen
from gait.ui.theme import MAIN
from gait.ui.widgets.chrome import BindingLabels
from gait.ui.widgets.commit_text import commit_label, detail_body, detail_heading, patch_text
from gait.ui.widgets.select_list import Row, SelectList


class CommitList(ListScreen):
    screen_id = "S01a"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "open", "commit details", key_display="⏎"),
        Binding("slash", "filter", "filter", key_display="/"),
        Binding("left", "back", show=False),
        Binding("right", "open", show=False),
        SPLIT_VIEW,
        BACK,
    ]

    def __init__(
        self, ref: str, commits: list[Commit], selected: str | None = None, *,
        in_main: set[str] | None = None, checkout_key: str | None = None, unfiltered: bool = False,
    ) -> None:
        super().__init__()
        self.ref = ref
        self.commits = commits
        self.initial_selection = selected
        self.in_main = in_main or set()
        self.checkout_key = checkout_key
        self.unfiltered = unfiltered

    @property
    def saved(self) -> ScreenState:
        return self.gait.ui_state.screen(f"{self.screen_id}:{self.ref}")

    def contents(self) -> ComposeResult:
        heading = Text(" Commits on ")
        heading.append(self.ref.removeprefix("refs/heads/").removeprefix("refs/remotes/"), style=MAIN)
        yield Static(heading, classes="pane-heading")
        field = Input(
            value="" if self.unfiltered else self.saved.filter, placeholder="Filter commits", id="commit-filter"
        )
        field.display = bool(field.value)
        yield field
        yield SelectList(self.saved, id="commit-rows")

    def on_mount(self) -> None:
        if self.initial_selection:
            self.saved.selection = self.initial_selection
        self.apply_filter(self.query_one(Input).value)

    def apply_filter(self, query: str) -> None:
        self.saved.filter = query
        needle = query.casefold()
        self.listing.set_rows([
            Row(commit.sha, commit_label(commit, full=True, dim=commit.sha in self.in_main))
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
        await self.gait.show_commit_details(chosen)


class CommitReview(ScrollScreen):
    screen_id = "S01a-detail"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "files", "changed files", key_display="⏎"),
        Binding("d", "diff", "whole diff"),
        Binding("left", "back", show=False),
        Binding("right", "files", show=False),
        SPLIT_VIEW,
        BACK,
    ]

    def __init__(self, details: CommitDetails) -> None:
        super().__init__()
        self.details = details

    def on_mount(self) -> None:
        # Runs before `ScrollScreen.on_mount`: a saved scroll position belongs to one commit.
        if self.saved.selection != self.details.commit.sha:
            self.saved.selection, self.saved.scroll = self.details.commit.sha, 0

    def contents(self) -> ComposeResult:
        heading, metadata = detail_heading(self.details)
        yield Static(heading)
        yield Static(metadata)
        with VerticalScroll(id="viewport", classes="history-content", can_focus=False):
            yield Static(detail_body(self.details))

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return action != "scroll_edge"

    def action_files(self) -> None:
        self.gait.push_history(CommitFiles(self.gait.view.repo, self.details))

    async def action_diff(self) -> None:
        await self.gait.show_patch(self.details)


class CommitFiles(FileBrowser):
    screen_id = "S08-commit"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("left", "back", show=False),
        Binding("right", "open", show=False),
        SPLIT_VIEW,
    ]

    def __init__(self, repo: Repository, details: CommitDetails) -> None:
        super().__init__(Review(repo, details.commit.sha, details.files, details=details))


class PatchView(BindingLabels, GaitScreen):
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
        SPLIT_VIEW,
        BACK,
    ]

    def __init__(self, details: CommitDetails, patch: str, path: Path | None, *, syntax: bool = True) -> None:
        super().__init__()
        self.details = details
        self.patch = patch
        self.file_path: Path | None = path
        self.syntax = syntax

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
        return patch_text(self.patch, syntax=self.syntax)

    def binding_label(self, action: str, default: str) -> str:
        return "" if self.gait.single_pane and action.startswith("file(") else default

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
        if self.gait.single_pane:
            if direction < 0:
                self.action_back()
            return
        paths = [file.path for file in self.details.files]
        if not paths:
            return
        start = paths.index(self.file_path) if self.file_path in paths else (-1 if direction > 0 else 0)
        path = paths[(start + direction) % len(paths)]
        try:
            patch = await commit_patch(self.gait.view.repo, self.details.commit.sha, path)
        except (CommandError, OSError) as error:
            self.reason(str(error))
            return
        self.file_path, self.patch = path, patch
        self.query_one("#patch-content", Static).update(self.render_patch())
        self.action_edge(False)
