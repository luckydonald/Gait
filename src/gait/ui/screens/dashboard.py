"""S01 dashboard and its drill-down panes."""

from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.events import ScreenResume
from textual.widgets import Static
from textual.worker import get_current_worker  # pyright: ignore[reportUnknownVariableType]

from gait.core.git.details import CommitDetails, commit_details, commit_patch
from gait.core.git.repo import Commit, Repository
from gait.core.git.runner import CommandError
from gait.core.repositories import read_repository_history, repository_paths, resolved_path
from gait.core.shorten import shorten_branch, shortest_path
from gait.core.state import ScreenState
from gait.ui.dialogs.actions import ActionEntry, ActionMenu
from gait.ui.dialogs.path_picker import PathPicker
from gait.ui.screens.base import ListScreen
from gait.ui.screens.history import CommitFiles, CommitList, CommitReview, PatchView
from gait.ui.screens.repository_view import CheckoutRow, RepositoryView, load_repository_view
from gait.ui.theme import BRANCH, DANGER, MAIN, SHA, ahead_behind_text
from gait.ui.widgets.chrome import BindingLabels
from gait.ui.widgets.commit_text import column, commit_label
from gait.ui.widgets.drill_panes import DrillFilesPane, DrillTextPane
from gait.ui.widgets.select_list import Row, SelectList

CHECKOUT_ACTIONS = {"rebase", "merge", "base", "log", "fetch", "pull", "remotes"}
CHECKOUT_BINDINGS = {f"command({name!r})" for name in CHECKOUT_ACTIONS} | {"worktrees", "fast_forward_or_fetch"}
OPEN_REPOSITORY_PATH = "open-path"
REPOSITORY_PREVIEW = "repository-preview"


def counts_text(row: CheckoutRow, main: str) -> str | Text:
    if row.name == main:
        return "(main)"
    if row.counts:
        return ahead_behind_text(row.counts)
    if row.branch and row.branch.remote:
        return "remote"
    return "–"


def checkout_label(row: CheckoutRow, view: RepositoryView) -> Text:
    label = column(shorten_branch(row.name, 16), 17, MAIN if row.name == view.main_branch else BRANCH)
    label.append_text(column(counts_text(row, view.main_branch), 10))
    label.append("✗ " if row.status and row.status.dirty else "  ", style=DANGER)
    label.append(shortest_path(row.worktree.path, view.primary) if row.worktree else "–")
    return label


def visible_checkouts(view: RepositoryView) -> tuple[CheckoutRow, ...]:
    incoming = view.incoming_main
    rows = tuple(row for row in view.rows if row.branch is not None or row.worktree is not None)
    return (incoming, *(row for row in rows if row.key != incoming.key)) if incoming else rows


class Dashboard(BindingLabels, ListScreen):
    screen_id = "S01"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("r", "command('rebase')", "rebase+ff into main"),
        Binding("m", "command('merge')", "merge into main"),
        Binding("b", "command('base')", "base/base"),
        Binding("l", "command('log')", "commits"),
        Binding("w", "worktrees", "worktrees & workspaces"),
        Binding("f", "fast_forward_or_fetch", "fetch --all"),
        Binding("F", "command('fetch')", "fetch --all", key_display="F"),
        Binding("p", "command('pull')", "pull"),
        Binding("o", "command('remotes')", "remotes"),
        Binding("a", "actions", "actions"),
        Binding("left", "drill(-1)", "navigate panes", key_display="←→"),
        Binding("right", "drill(1)", "navigate panes", key_display="←→"),
        Binding("shift+tab,escape", "drill(-1)", show=False),
        Binding("tab", "drill(1)", show=False),
        Binding("enter", "open", "open", key_display="⏎"),
        Binding("f11", "single_pane", "single pane view", key_display="F11"),
        Binding("d", "whole_diff", "whole diff"),
        Binding("h", "syntax", "syntax"),
        Binding("c", "command('resume')", "continue", show=False),
        Binding("A", "command('abort')", "abort", show=False, key_display="A"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.focus_level = 1
        self.visible_levels: tuple[int, ...] = ()
        self.commits: list[Commit] = []
        self.in_main: set[str] = set()
        self.commit_checkout: tuple[str, str | None] | None = None
        self.pinned_checkout: tuple[str, str | None] | None = None
        self.details: CommitDetails | None = None
        self.files_commit: str | None = None
        self.patch_key: tuple[str, Path] | None = None
        self.patch = ""
        self.syntax = True

    def contents(self) -> ComposeResult:
        yield Static(self.resume_banner(), id="resume-banner", markup=False)
        with Horizontal(id="dashboard-panes"):
            with Vertical(id="dashboard-repositories-pane", classes="dashboard-pane"):
                yield Static(" Repositories", classes="pane-heading")
                yield SelectList(ScreenState(), id="dashboard-repositories")
            with Vertical(id="dashboard-repository-preview", classes="dashboard-pane"):
                yield Static(" Worktrees / workspaces", classes="pane-heading")
                yield Static(id="repository-preview-message", classes="pane-heading dim", markup=False)
                yield SelectList(ScreenState(), id="repository-preview-rows", active=False)
            with Vertical(id="dashboard-left", classes="dashboard-pane"):
                yield Static(" Worktrees / workspaces", classes="pane-heading")
                yield SelectList(self.saved, id="dashboard-branches")
            with Vertical(id="dashboard-right", classes="dashboard-pane"):
                yield Static(id="dashboard-commit-heading", classes="pane-heading")
                yield SelectList(self.gait.ui_state.screen("S01-commits"), id="dashboard-commits", active=False)
            yield DrillTextPane("Commit details", id="dashboard-details-pane")
            yield DrillFilesPane(self.gait.ui_state.screen("S01-files"))
            yield DrillTextPane("File diff", id="dashboard-diff-pane")

    def resume_banner(self) -> Text:
        message = Text()
        operation = self.gait.active_operation
        if operation:
            message.append(f" ! Unfinished {operation.kind}: ")
            message.append(operation.branch, style=f"{BRANCH} on #121212")
            message.append(" onto ")
            message.append(operation.destination, style=f"{MAIN} on #121212")
            if operation.commits:
                completed_offset = 1 if operation.phase == "paused" else 0
                step = max(0, min(operation.index - completed_offset, len(operation.commits) - 1))
                message.append(f", stopped at {step + 1}/{len(operation.commits)} (")
                message.append(operation.commits[step][:8], style=f"{SHA} on #121212")
                message.append(")")
            message.append(".  c) continue  A) abort")
        elif self.gait.view.adopted:
            _, adopted = self.gait.view.adopted
            count = len(adopted.unmerged)
            message.append(
                f" ! git {adopted.kind} in progress (not started by Gait), {count} conflicting "
                f"{'file' if count == 1 else 'files'}.  c) resolve in Gait  A) abort"
            )
        return message

    @property
    def branches(self) -> SelectList:
        return self.query_one("#dashboard-branches", SelectList)

    @property
    def repositories(self) -> SelectList:
        return self.query_one("#dashboard-repositories", SelectList)

    @property
    def repository_preview(self) -> SelectList:
        return self.query_one("#repository-preview-rows", SelectList)

    @property
    def commit_list(self) -> SelectList:
        return self.query_one("#dashboard-commits", SelectList)

    @property
    def files_pane(self) -> DrillFilesPane:
        return self.query_one(DrillFilesPane)

    @property
    def details_pane(self) -> DrillTextPane:
        return self.query_one("#dashboard-details-pane", DrillTextPane)

    @property
    def diff_pane(self) -> DrillTextPane:
        return self.query_one("#dashboard-diff-pane", DrillTextPane)

    @property
    def listing(self) -> SelectList:
        if self.focus_level == 0:
            return self.repositories
        if self.focus_level == 2:
            return self.commit_list
        if self.focus_level == 4:
            return self.files_pane.listing
        return self.branches

    @property
    def text_pane(self) -> DrillTextPane | None:
        if self.focus_level == 3:
            return self.details_pane
        if self.focus_level == 5:
            return self.diff_pane
        return None

    @property
    def selected_checkout(self) -> CheckoutRow | None:
        selected = self.branches.selected
        return next((row for row in self.checkout_rows() if selected and row.key == selected.key), None)

    @property
    def checkout_identity(self) -> tuple[str, str | None] | None:
        row = self.selected_checkout
        return (row.key, row.head) if row else None

    @property
    def selected_commit(self) -> Commit | None:
        selected = self.commit_list.selected
        return next((commit for commit in self.commits if selected and commit.sha == selected.key), None)

    @property
    def selected_path(self) -> Path | None:
        selected = self.files_pane.listing.selected
        return Path(selected.key) if selected else None

    @property
    def remote_selected(self) -> bool:
        row = self.selected_checkout
        return bool(row and row.branch and row.branch.remote)

    def binding_label(self, action: str, default: str) -> str:
        if action.startswith("move(") and self.text_pane:
            return "scroll"
        size = self.gait.size
        if action in CHECKOUT_BINDINGS and (size.width < 60 or size.height < 25):
            return ""
        if action == "command('fetch')":
            return default if self.remote_selected else ""
        if self.remote_selected:
            return {
                "command('rebase')": "",
                "command('merge')": "merge",
                "fast_forward_or_fetch": "fast-forward",
            }.get(action, default)
        return default

    def binding_display(self, action: str, default: str) -> str:
        return "↑↓/PgUp/PgDn" if action.startswith("move(") and self.text_pane else default

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "command" and parameters and parameters[0] in CHECKOUT_ACTIONS:
            return 1 <= self.focus_level <= 2 and (parameters != ("rebase",) or not self.remote_selected)
        if action in {"worktrees", "fast_forward_or_fetch"}:
            return 1 <= self.focus_level <= 2
        if action == "actions":
            return self.focus_level > 0
        if action == "single_pane":
            return self.focus_level > 0 and not self.gait.single_pane
        if action == "whole_diff":
            return self.focus_level == 3
        if action == "syntax":
            return self.focus_level == 5
        return True

    def checkout_rows(self) -> tuple[CheckoutRow, ...]:
        return visible_checkouts(self.gait.view)

    def refresh_checkout_rows(self) -> None:
        banner = self.query_one("#resume-banner", Static)
        message = self.resume_banner()
        banner.update(message)
        banner.display = bool(message)
        rows = [Row(row.key, checkout_label(row, self.gait.view)) for row in self.checkout_rows()]
        self.branches.set_rows(rows)
        if self.pinned_checkout != self.checkout_identity:
            self.pinned_checkout = None

    async def refresh_rows(self) -> None:
        checkout_key = self.branches.saved.selection
        sha = self.commit_list.saved.selection
        self.refresh_checkout_rows()
        if checkout_key != self.branches.saved.selection:
            self.focus_level = 1
        if not self.gait.single_pane or self.focus_level > 1:
            if self.focus_level <= 2 or self.commit_checkout != self.checkout_identity:
                await self.refresh_commits()
                if sha != self.commit_list.saved.selection:
                    self.focus_level = min(self.focus_level, 2)
            await self.refresh_drill()
        else:
            self.show_levels()

    async def refresh_commits(self) -> None:
        checkout = self.selected_checkout
        if checkout is None or checkout.head is None:
            self.update_commits([], set())
            return
        if self.pinned_checkout == self.checkout_identity:
            return
        view = self.gait.view
        ref = checkout.commit_ref
        assert ref is not None
        in_main: set[str]
        try:
            commits = await view.repo.log(ref)
            in_main = await self.gait.commits_in_main(commits, tip=commits[0].sha) if commits else set()
        except (CommandError, OSError) as error:
            self.reason(str(error))
            commits = []
            in_main = set()
        if view is self.gait.view and checkout == self.selected_checkout:
            self.update_commits(commits, in_main)

    def update_commits(self, commits: list[Commit], in_main: set[str]) -> None:
        self.commit_checkout = self.checkout_identity
        self.commits, self.in_main = commits, in_main
        heading = Text(" Recent commits")
        if checkout := self.selected_checkout:
            color = MAIN if checkout.name == self.gait.view.main_branch else BRANCH
            heading.append(" on ").append(checkout.name, style=color)
        self.query_one("#dashboard-commit-heading", Static).update(heading)
        listing = self.commit_list
        previous = listing.saved.selection
        listing.set_rows([Row(commit.sha, commit_label(commit, dim=commit.sha in in_main)) for commit in commits])
        if listing.saved.selection != previous:
            listing.saved.scroll = 0
            listing.scroll_home(animate=False, immediate=True)
        self.reset_files(self.selected_commit)

    def reset_files(self, commit: Commit | None) -> None:
        sha = commit.sha if commit else None
        if self.files_commit == sha:
            return
        self.files_commit = sha
        listing = self.files_pane.listing
        listing.saved.selection = None
        listing.saved.scroll = 0
        listing.set_rows([])
        listing.scroll_home(animate=False, immediate=True)

    async def load_details(self, commit: Commit) -> bool:
        if self.details and self.details.commit.sha == commit.sha:
            return True
        try:
            self.details = await commit_details(self.gait.view.repo, commit)
        except (CommandError, OSError) as error:
            self.details = None
            self.details_pane.clear_content()
            self.reason(str(error))
            return False
        self.details_pane.show_details(self.details)
        self.details_pane.scroll_edge()
        return True

    async def load_patch(self, details: CommitDetails, path: Path) -> bool:
        key = details.commit.sha, path
        if self.patch_key == key:
            return True
        try:
            self.patch = await commit_patch(self.gait.view.repo, *key)
        except (CommandError, OSError) as error:
            self.patch_key = None
            self.diff_pane.clear_content()
            self.reason(str(error))
            return False
        self.patch_key = key
        self.diff_pane.show_patch(path, self.patch, syntax=self.syntax)
        self.diff_pane.scroll_edge()
        return True

    async def refresh_drill(self, *, path: Path | None = None) -> None:
        commit = self.selected_commit
        self.reset_files(commit)
        if self.focus_level >= 2:
            if commit is None:
                self.focus_level = 1
            elif await self.load_details(commit):
                assert self.details
                if self.focus_level >= 3:
                    if not self.details.files:
                        self.focus_level = 3
                    elif not self.files_pane.listing.rows or path is not None:
                        if path is not None:
                            self.files_pane.listing.saved.selection = path.as_posix()
                        self.files_pane.show_files(self.details)
                if self.focus_level >= 4:
                    selected = self.selected_path
                    if selected is None:
                        self.focus_level = 3
                    elif not await self.load_patch(self.details, selected):
                        self.focus_level = 4
            else:
                self.focus_level = 2
        self.show_levels()

    def show_levels(self) -> None:
        level = self.focus_level
        if self.gait.single_pane:
            visible = (0,) if level == 0 else (1,)
        elif level == 5 or (level == 3 and self.details is not None and not self.details.files):
            visible = (level - 1, level)
        else:
            visible = (level, level + 1)
        self.visible_levels = visible
        panes = (
            self.query_one("#dashboard-repositories-pane", Vertical),
            self.query_one("#dashboard-left", Vertical),
            self.query_one("#dashboard-right", Vertical),
            self.details_pane, self.files_pane, self.diff_pane,
        )
        for number, pane in enumerate(panes):
            pane.display = number in visible and (number != 1 or level != 0)
            pane.set_class(len(visible) == 2 and number == visible[0], "dashboard-leading")
            pane.set_class(number == level, "drill-focused")
        for number, listing in ((1, self.branches), (2, self.commit_list), (4, self.files_pane.listing)):
            if listing.active != (number == level):
                listing.active = number == level
                listing.redraw()
        self.query_one("#dashboard-repository-preview", Vertical).display = visible == (0, 1)
        self.refresh_bindings()

    async def on_mount(self) -> None:
        self.show_levels()
        await self.refresh_rows()

    def on_screen_resume(self, event: ScreenResume) -> None:
        if self.is_mounted:
            self.call_next(self.resume_dashboard)

    async def resume_dashboard(self) -> None:
        if self.gait.screen is self:
            if self.focus_level == 0:
                await self.sync_layout()
                return
            try:
                if checkout := self.selected_checkout:
                    await self.gait.refresh_changed_checkout(checkout)
            except (CommandError, OSError) as error:
                self.reason(str(error))
            await self.refresh_rows()
            await self.sync_layout()

    async def sync_layout(self) -> None:
        if self.gait.screen is not self:
            return
        if self.gait.single_pane and self.focus_level > 1:
            for entry in self.narrow_history_chain():
                self.gait.push_history(entry)
        elif self.gait.single_pane != (len(self.visible_levels) == 1):
            if self.focus_level == 0:
                self.show_levels()
                self.refresh_repository_preview()
            else:
                await self.refresh_rows()

    def save(self) -> None:
        # A replaced dashboard has already saved to its repository's store.
        if self in self.gait.screen_stack:
            super().save()

    async def show_repositories(self) -> None:
        view = self.gait.view
        current = resolved_path(view.primary) or view.primary
        projects = (project.path for project in view.overview.projects) if view.overview else ()
        paths = await repository_paths(current, [
            *read_repository_history(), *self.gait.ui_state.recent_repositories, *projects,
        ])
        if self.gait.screen is not self:
            return
        rows: list[Row] = []
        for path in paths:
            label = Text(path.name or str(path), style=MAIN if path == current else BRANCH)
            if path == current:
                label.append(" (open)", style="dim")
            label.append(f" {shortest_path(path, current)}", style="dim")
            rows.append(Row(str(path), label))
        rows.append(Row(OPEN_REPOSITORY_PATH, Text("open path…")))
        self.repositories.saved.selection = str(current)
        self.repositories.set_rows(rows)
        self.focus_level = 0
        self.show_levels()
        self.refresh_repository_preview()

    @property
    def selected_repository_path(self) -> Path | None:
        selected = self.repositories.selected
        return Path(selected.key) if selected and selected.key != OPEN_REPOSITORY_PATH else None

    def preview_message(self, message: str) -> None:
        notice = self.query_one("#repository-preview-message", Static)
        notice.update(message)
        notice.display = bool(message)

    def refresh_repository_preview(self) -> None:
        self.repository_preview.saved.selection = None
        self.repository_preview.saved.scroll = 0
        self.repository_preview.set_rows([])
        self.repository_preview.scroll_home(animate=False, immediate=True)
        self.preview_message("")
        if not self.gait.single_pane and (path := self.selected_repository_path):
            self.preview_message(" Loading checkout preview…")
            self.run_worker(
                self.load_repository_preview(path, self.gait.view), group=REPOSITORY_PREVIEW, exclusive=True,
            )
        else:
            self.workers.cancel_group(self, REPOSITORY_PREVIEW)  # pyright: ignore[reportUnknownMemberType]

    async def load_repository_preview(self, path: Path, current: RepositoryView) -> None:
        error = ""
        rows: list[Row] = []
        try:
            view = current if path == resolved_path(current.primary) else await load_repository_view(
                await Repository.open(path), preview_from=current,
            )
            rows = [Row(row.key, checkout_label(row, view)) for row in visible_checkouts(view)]
        except (CommandError, OSError, ValueError) as failure:
            error = f" Preview unavailable: {failure}"
        if not get_current_worker().is_cancelled and self.focus_level == 0 and path == self.selected_repository_path:
            self.preview_message(error)
            self.repository_preview.set_rows(rows)

    async def leave_repositories(self) -> None:
        self.workers.cancel_group(self, REPOSITORY_PREVIEW)  # pyright: ignore[reportUnknownMemberType]
        self.focus_level = 1
        await self.refresh_rows()

    async def open_repository(self) -> None:
        if (selected := self.repositories.selected) is None:
            return
        if selected.key == OPEN_REPOSITORY_PATH:
            self.gait.push_screen(PathPicker(self.gait.view.repo.root, local_only=True), self.open_repository_path)
        elif self.selected_repository_path == resolved_path(self.gait.view.primary):
            await self.leave_repositories()
        else:
            await self.open_repository_path(selected.key)

    async def open_repository_path(self, path: str | None) -> None:
        if path is not None:
            await self.gait.switch_repository(self, path)

    async def action_move(self, offset: int) -> None:
        if pane := self.text_pane:
            pane.scroll_lines(offset * 3)
        else:
            await super().action_move(offset)

    async def action_page(self, direction: int) -> None:
        if pane := self.text_pane:
            pane.scroll_page(direction)
        else:
            await super().action_page(direction)

    async def action_edge(self, position: int) -> None:
        if pane := self.text_pane:
            pane.scroll_edge(end=position < 0)
        else:
            await super().action_edge(position)

    async def selection_changed(self) -> None:
        if self.focus_level == 0:
            self.refresh_repository_preview()
            return
        if self.focus_level == 1 and self.checkout_identity != self.pinned_checkout:
            self.pinned_checkout = None
        if not self.gait.single_pane:
            if self.focus_level == 1 and self.checkout_identity != self.commit_checkout:
                await self.refresh_commits()
            await self.refresh_drill()
        await super().selection_changed()

    async def action_drill(self, direction: int) -> None:
        if direction < 0:
            if self.focus_level == 1:
                await self.show_repositories()
            elif self.focus_level > 1:
                self.focus_level -= 1
                if self.focus_level == 1 and self.commit_checkout != self.checkout_identity:
                    await self.refresh_commits()
                await self.refresh_drill()
            return
        if self.focus_level == 0:
            await self.open_repository()
            return
        if self.gait.single_pane:
            await self.open_checkout()
            return
        if self.focus_level == 1 and not self.commits:
            self.reason("This row has no Git commits.")
            return
        if self.focus_level == 2 and self.selected_commit is None:
            self.reason("No commit is selected.")
            return
        if self.focus_level == 3 and (self.details is None or not self.details.files):
            return
        if self.focus_level < 5:
            self.focus_level += 1
            await self.refresh_drill()

    async def open_checkout(self) -> None:
        if chosen := self.selected_checkout:
            await self.gait.show_checkout_commits(chosen)
        else:
            self.reason("No checkout is selected.")

    def history_list(self) -> CommitList:
        checkout = self.selected_checkout
        commit = self.selected_commit
        assert checkout is not None and commit is not None
        ref = checkout.commit_ref
        assert ref is not None
        return CommitList(ref, self.commits, commit.sha, in_main=self.in_main, checkout_key=checkout.key, unfiltered=True)

    def history_files(self, details: CommitDetails) -> CommitFiles:
        state = self.gait.ui_state.screen(CommitFiles.screen_id)
        state.browser_mode = "diff"
        state.filter = ""
        state.directory = ""
        state.scroll = 0
        state.selection = self.selected_path.as_posix() if self.selected_path else None
        return CommitFiles(self.gait.view.repo, details)

    def history_patch(self, details: CommitDetails, path: Path) -> PatchView:
        return PatchView(details, self.patch, path, syntax=self.syntax)

    def narrow_history_chain(self) -> list[CommitList | CommitReview | CommitFiles | PatchView]:
        level = self.focus_level
        assert level >= 2
        history = self.history_list()
        chain: list[CommitList | CommitReview | CommitFiles | PatchView] = [history]
        if level >= 3 and (details := self.details):
            chain.append(CommitReview(details))
            if level >= 4:
                chain.append(self.history_files(details))
                if level == 5 and (path := self.selected_path):
                    chain.append(self.history_patch(details, path))
        self.focus_level = 1
        self.show_levels()
        return chain

    async def restore_drill(
        self, row: CheckoutRow, level: int, *, sha: str | None = None, path: Path | None = None,
        commits: list[Commit] | None = None, in_main: set[str] | None = None,
    ) -> None:
        self.branches.saved.selection = row.key
        self.refresh_checkout_rows()
        self.focus_level = level
        if commits is not None:
            self.pinned_checkout = self.checkout_identity
            self.commit_list.saved.selection = sha
            self.update_commits(commits, in_main or set())
        else:
            await self.refresh_commits()
        await self.refresh_drill(path=path)

    async def action_open(self) -> None:
        level = self.focus_level
        if level == 0:
            await self.open_repository()
        elif level == 1:
            chosen = self.selected_checkout
            if chosen and chosen == self.gait.view.incoming_main:
                await self.gait.show_main_upstream(self, chosen)
            else:
                await self.open_checkout()
        elif level == 2 and self.selected_commit:
            self.gait.push_history(self.history_list())
        elif self.details and level == 3:
            self.gait.push_history(CommitReview(self.details))
        elif self.details and level == 4:
            self.gait.push_history(self.history_files(self.details))
        elif self.details and level == 5 and (path := self.selected_path):
            self.gait.push_history(self.history_patch(self.details, path))

    async def action_single_pane(self) -> None:
        if self.focus_level == 1:
            self.open_worktrees(self.branches.saved.selection)
        else:
            await self.action_open()

    def open_worktrees(self, selected: str | None = None) -> None:
        from gait.ui.screens.worktrees import Worktrees

        self.gait.push_history(Worktrees(selected))

    def action_worktrees(self) -> None:
        self.open_worktrees()

    def action_actions(self) -> None:
        checkout = self.selected_checkout
        dialog = ActionMenu(
            checkout, self.gait.view.main_branch,
            operation_in_progress=self.gait.active_operation is not None or self.gait.view.adopted is not None,
        )

        async def selected(entry: ActionEntry | None) -> None:
            if entry is None:
                return
            if entry.unavailable:
                self.reason(entry.unavailable)
            elif entry.action == "worktrees":
                self.action_worktrees()
            else:
                await self.gait.dashboard_action(entry.action, checkout, screen=self)

        self.gait.push_screen(dialog, selected)

    async def action_whole_diff(self) -> None:
        if self.details:
            await self.gait.show_patch(self.details)

    def set_syntax(self, enabled: bool) -> None:
        if self.syntax != enabled:
            self.syntax = enabled
            if self.patch_key:
                self.diff_pane.show_patch(self.patch_key[1], self.patch, syntax=enabled)

    def action_syntax(self) -> None:
        self.set_syntax(not self.syntax)

    async def action_fast_forward_or_fetch(self) -> None:
        await self.action_command("fast-forward" if self.remote_selected else "fetch")

    async def action_command(self, name: str) -> None:
        await self.gait.dashboard_action(name, self.selected_checkout, screen=self)
