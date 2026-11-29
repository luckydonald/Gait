"""S20 commit selection, branch browsing and expandable merges."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import Input, Static

from gait.core.git.details import commit_details
from gait.core.git.repo import Branch, Commit
from gait.core.rewrite import pushed_commits
from gait.core.state import ScreenState
from gait.ui.dialogs.picker import PickerDialog
from gait.ui.screens.base import BACK, ListScreen
from gait.ui.screens.history import CommitReview
from gait.ui.theme import BRANCH, MAIN
from gait.ui.widgets.commit_text import commit_label
from gait.ui.widgets.select_list import Row, SelectList


class RecentCommits(ListScreen):
    screen_id = "S20"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("space", "toggle_commit", "select", key_display="␣"),
        Binding("R", "rename", "rename selected", key_display="R"),
        Binding("P", "cherry(False)", "cherry-pick selected…", key_display="P"),
        Binding("O", "cherry(True)", "cherry-pick to other repo…", key_display="O"),
        Binding("right", "expand(True)", "collapse/expand merge", key_display="←→"),
        Binding("left", "expand(False)", "collapse/expand merge", key_display="←→"),
        Binding("enter", "details", "details", key_display="⏎"),
        Binding("b", "branch_picker", "branch"),
        Binding("slash", "filter", "filter", key_display="/"),
        BACK,
    ]

    def __init__(self, branch: Branch, commits: list[Commit], in_main: set[str]) -> None:
        super().__init__()
        self.branch = branch
        self.commits = commits
        self.in_main = in_main
        self.children_by_merge: dict[str, list[Commit]] = {}
        self.pushed: dict[str, tuple[str, ...]] = {}

    @property
    def saved(self) -> ScreenState:
        return self.gait.ui_state.screen(f"{self.screen_id}:{self.branch.ref}")

    def contents(self) -> ComposeResult:
        yield Static(id="recent-title")
        field = Input(value=self.saved.filter, placeholder="Filter commits", id="recent-filter")
        field.display = bool(self.saved.filter)
        yield field
        yield Static("   sel  sha      date         author          message", classes="dim")
        yield SelectList(self.saved, id="recent-rows")

    async def on_mount(self) -> None:
        for sha in self.saved.expanded:
            commit = next((value for value in self.commits if value.sha == sha), None)
            if commit:
                await self.load_children(commit)
        await self.refresh_pushed()
        self.redraw_commits()

    async def refresh_pushed(self) -> None:
        try:
            if any(row.branch and row.branch.remote for row in self.gait.view.rows):
                self.pushed = await pushed_commits(self.gait.view.repo, tuple(item.sha for item in self.commits))
        except RuntimeError:
            self.pushed = {}

    def ordered_commits(self) -> list[Commit]:
        return [commit for row in self.commits for commit in (row, *self.children_by_merge.get(row.sha, []))]

    @property
    def chosen(self) -> Commit | None:
        return next((commit for commit in self.ordered_commits() if commit.sha == self.saved.selection), None)

    def selected(self) -> tuple[Commit, ...]:
        picked = set(self.saved.multi_select)
        ordered = {commit.sha: commit for commit in reversed(self.ordered_commits()) if commit.sha in picked}
        return tuple(ordered.values())

    def redraw_commits(self) -> None:
        heading = Text(" Recent commits   ⎇ ").append(self.branch.name, style=MAIN)
        heading.append(f" ▾   {len(self.selected())} selected")
        self.query_one("#recent-title", Static).update(heading)
        rows: list[Row] = []
        needle = self.saved.filter.casefold()
        main = self.gait.main_branch
        show_divider = not needle and main is not None and self.branch.ref != main.ref

        def row_for(commit: Commit, prefix: str = "", *, dim: bool = False) -> Row:
            chosen = commit.sha in self.saved.multi_select
            label = Text("[x] " if chosen else "[ ] ")
            label.append(prefix, style=BRANCH)
            label.append_text(commit_label(commit, full=True))
            if commit.sha in self.pushed:
                label.append(" ⇡", style="dim")
            if dim or commit.sha in self.in_main:
                label.stylize_before("dim")
            return Row(commit.sha, label)

        for commit in self.commits:
            if show_divider and commit.sha in self.in_main:
                rows.append(Row("fork", Text(f"── {self.gait.view.main_branch} (main) ──", style="dim"), False))
                show_divider = False
            if needle and needle not in f"{commit.sha} {commit.subject} {commit.author}".casefold():
                continue
            expanded = commit.sha in self.saved.expanded
            prefix = ("▾ " if expanded else "▸ ") if len(commit.parents) > 1 else ""
            rows.append(row_for(commit, prefix, dim=bool(prefix)))
            if expanded:
                items = self.children_by_merge.get(commit.sha, [])
                count = len(items) if f"more:{commit.sha}" in self.saved.expanded else 2
                rows.extend(row_for(child, "│ ") for child in items[:count])
                if len(items) > count:
                    rows.append(Row(f"more:{commit.sha}", Text(f"    │ … {len(items) - count} more", style="dim")))
        self.listing.set_rows(rows)
        self.gait.persist_ui()

    async def load_children(self, commit: Commit) -> None:
        if len(commit.parents) < 2 or commit.sha in self.children_by_merge:
            return
        children: list[Commit] = []
        seen: set[str] = set()
        for parent in commit.parents[1:]:
            for child in reversed(await self.gait.view.repo.commits_between(commit.parents[0], parent)):
                if child.sha not in seen:
                    children.append(child)
                    seen.add(child.sha)
        self.in_main.update(await self.gait.commits_in_main(children, tip=commit.sha))
        self.children_by_merge[commit.sha] = children

    async def action_expand(self, expand: bool) -> None:
        commit = self.chosen
        if commit is None or len(commit.parents) < 2:
            return
        if expand and commit.sha not in self.saved.expanded:
            await self.load_children(commit)
            self.saved.expanded.append(commit.sha)
        elif not expand and commit.sha in self.saved.expanded:
            self.saved.expanded.remove(commit.sha)
        self.redraw_commits()

    def action_toggle_commit(self) -> None:
        commit = self.chosen
        if commit is None:
            return
        if commit.sha in self.saved.multi_select:
            self.saved.multi_select.remove(commit.sha)
        else:
            self.saved.multi_select.append(commit.sha)
        self.redraw_commits()

    async def action_details(self) -> None:
        selected = self.saved.selection or ""
        if selected.startswith("more:"):
            self.saved.expanded.append(selected)
            self.redraw_commits()
        elif commit := self.chosen:
            self.gait.push_screen(CommitReview(await commit_details(self.gait.view.repo, commit)))

    async def action_branch_picker(self) -> None:
        branches = await self.gait.view.repo.branches()
        self.gait.push_screen(PickerDialog("Choose a branch", [(branch, Text(branch.name)) for branch in branches], self.branch), self.change_branch)

    async def change_branch(self, branch: Branch | None) -> None:
        if branch is not None and branch.ref != self.branch.ref:
            await self.gait.show_recent(branch, replace=True)

    async def action_rename(self) -> None:
        picked = self.selected()
        if self.branch.remote or not picked:
            self.reason("Select commits on a local branch first.")
            return
        await self.gait.rename_selected(self, self.branch, picked)

    async def action_cherry(self, cross_repo: bool) -> None:
        picked = self.selected()
        if not picked:
            self.reason("Select commits with Space first.")
            return
        await self.gait.choose_cherry(self, self.branch, picked, cross_repo=cross_repo)

    def action_filter(self) -> None:
        field = self.query_one(Input)
        field.display = True
        field.focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        self.saved.filter = event.value
        self.redraw_commits()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.set_focus(None)

    def action_back(self) -> None:
        field = self.query_one(Input)
        if field.has_focus:
            self.set_focus(None)
            field.display = bool(field.value)
        else:
            super().action_back()
