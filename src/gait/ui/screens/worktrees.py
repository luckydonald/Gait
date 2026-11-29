"""S02 Git worktrees and Paseo workspaces."""

from collections import Counter
from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import Static

from gait.core.shorten import shortest_path
from gait.ui.screens.base import BACK, SPLIT_VIEW, ListScreen
from gait.ui.screens.dashboard import counts_text
from gait.ui.screens.repository_view import CheckoutRow
from gait.ui.theme import BRANCH, DANGER, MAIN, OPERATION, SHA
from gait.ui.widgets.commit_text import column
from gait.ui.widgets.fitted_pane import FittedPane
from gait.ui.widgets.select_list import Row, SelectList


class Worktrees(ListScreen):
    screen_id = "S02"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("r", "command('rebase')", "rebase+ff"),
        Binding("m", "command('merge')", "merge"),
        Binding("P", "command('cherry-pick')", "cherry-pick from", key_display="P"),
        Binding("x", "command('cleanup')", "cleanup"),
        Binding("enter", "open", "commits", key_display="⏎"),
        SPLIT_VIEW,
        BACK,
    ]

    def __init__(self, selected: str | None = None) -> None:
        super().__init__()
        self.initial_selection = selected

    def contents(self) -> ComposeResult:
        view = self.gait.view
        with FittedPane(minimum_list_height=1):
            yield Static(" Worktrees & workspaces\n", classes="pane-heading")
            header = self.fields("branch", "path", f"vs {view.main_branch}", "state", "paseo workspace", "agents")
            yield Static(Text("   ").append_text(header))
            yield SelectList(self.saved, id="worktree-rows")
            yield Static(id="worktree-details")
            if view.paseo is None:
                yield Static(" paseo not found in $PATH, workspace integration disabled", classes="dim")
            elif view.overview is None:
                yield Static(" Paseo workspace data is unavailable", classes="dim")

    def fields(
        self, branch: str, path: str, counts: str | Text, state: str, workspace: str, agents: str,
        *, main: bool = False, dirty: bool = False, remote: bool = False, running: bool = False,
    ) -> Text:
        result = column(branch, 18, MAIN if main else BRANCH)
        result.append_text(column(path, 20))
        result.append_text(column(counts, 14, "dim" if remote else ""))
        result.append_text(column(state, 10, DANGER if dirty else ""))
        if self.gait.view.overview is not None:
            result.append_text(column(workspace, 23))
            result.append(agents, style=OPERATION if running else "")
        return result

    def row_label(self, row: CheckoutRow) -> Text:
        view = self.gait.view
        dirty = bool(row.status and row.status.dirty)
        states = self.agent_counts(row)
        agents = ", ".join(f"{count} {state}" for state, count in states.items()) or "–"
        result = self.fields(
            row.name, shortest_path(row.worktree.path, view.primary) if row.worktree else "–",
            counts_text(row, view.main_branch), "✗ dirty" if dirty else "clean" if row.status else "–",
            row.workspace.title if row.workspace else "–", agents,
            main=row.name == view.main_branch, dirty=dirty, remote=bool(row.branch and row.branch.remote),
            running=states.get("running", 0) > 0,
        )
        if row.workspace and row.worktree is None:
            result.stylize("italic")
        return result

    def agent_counts(self, row: CheckoutRow) -> Counter[str]:
        view = self.gait.view
        return Counter(agent.status for agent in view.overview.agents_in(row.workspace)) if view.overview and row.workspace else Counter()

    @property
    def chosen(self) -> CheckoutRow | None:
        selected = self.listing.selected
        return next((row for row in self.gait.view.rows if selected and row.key == selected.key), None)

    async def on_mount(self) -> None:
        rows = [row for row in self.gait.view.rows if row.worktree is not None or row.workspace is not None]
        if self.initial_selection and any(row.key == self.initial_selection for row in rows):
            self.saved.selection = self.initial_selection
        self.listing.set_rows([Row(row.key, self.row_label(row)) for row in rows])
        self.query_one(FittedPane).refit()
        await self.update_details()

    async def selection_changed(self) -> None:
        await super().selection_changed()
        self.run_worker(self.update_details(), group="worktree-details", exclusive=True)

    async def update_details(self) -> None:
        row = self.chosen
        detail = self.query_one("#worktree-details", Static)
        if row is None:
            detail.update("")
            self.query_one(FittedPane).refit()
            return
        text = Text(f" {row.name}\n", style=MAIN if row.name == self.gait.view.main_branch else BRANCH)
        if row.head:
            commits = await self.gait.view.repo.log(row.head, 1)
            if commits:
                commit = commits[0]
                text.append("   last commit  ", style="white")
                text.append(commit.short, style=SHA)
                text.append(f"  {commit.date[5:]} {commit.authored_at[11:16]}  {commit.subject}\n", style="white")
        if row.workspace:
            states = self.agent_counts(row)
            activity = ", ".join(f"{count} {state}" for state, count in states.items()) or "no agents"
            text.append(f'   paseo        workspace "{row.workspace.title}", {activity}', style="white")
        detail.update(text)
        self.query_one(FittedPane).refit()

    async def action_open(self) -> None:
        if self.chosen:
            await self.gait.show_checkout_commits(self.chosen)

    async def action_command(self, name: str) -> None:
        await self.gait.dashboard_action(name, self.chosen, screen=self)
