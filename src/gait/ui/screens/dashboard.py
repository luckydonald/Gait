"""S01 dashboard and its two independently navigable panes."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.events import ScreenResume
from textual.widgets import Static

from gait.core.git.repo import Commit
from gait.core.git.runner import CommandError
from gait.core.shorten import cell_width, shorten_branch, shortest_path, take_cells
from gait.ui.screens.base import ListScreen
from gait.ui.screens.repository_view import CheckoutRow
from gait.ui.theme import BRANCH, DANGER, MAIN, SHA, ahead_behind_text
from gait.ui.widgets.chrome import BindingLabels
from gait.ui.widgets.select_list import Row, SelectList


def column(text: str | Text, width: int, style: str = "") -> Text:
    if isinstance(text, str):
        clipped = text if cell_width(text) <= width else take_cells(text, width - 1) + "…"
        return Text().append(clipped + " " * (width - cell_width(clipped)), style=style)
    result = Text(style=style)
    if cell_width(text.plain) > width:
        clipped = take_cells(text.plain, width - 1)
        result.append_text(text[:len(clipped)]).append("…")
    else:
        result.append_text(text)
    result.pad_right(max(0, width - cell_width(result.plain)))
    return result


def counts_text(row: CheckoutRow, main: str) -> str | Text:
    if row.name == main:
        return "(main)"
    if row.counts:
        return ahead_behind_text(row.counts)
    if row.branch and row.branch.remote:
        return "remote"
    return "–"


def commit_label(commit: Commit, *, full: bool = False, dim: bool = False) -> Text:
    line = Text().append(commit.short, style=SHA)
    line.append(f"  {commit.date[5:]}")
    if full:
        line.append(f" {commit.authored_at[11:16]}  ")
        line.append_text(column(commit.author, 14))
    line.append(f"  {commit.subject}")
    if dim:
        line.stylize_before("dim")
    return line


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
        Binding("left", "pane('left')", "switch pane", key_display="←→/tab"),
        Binding("right", "pane('right')", "switch pane", key_display="←→/tab"),
        Binding("tab,shift+tab", "pane('next')", "switch pane", key_display="←→/tab"),
        Binding("enter", "open", "open", key_display="⏎"),
        Binding("c", "command('resume')", "continue", show=False),
        Binding("A", "command('abort')", "abort", show=False, key_display="A"),
    ]

    def contents(self) -> ComposeResult:
        yield Static(self.resume_banner(), id="resume-banner", markup=False)
        with Horizontal(id="dashboard-panes"):
            with Vertical(id="dashboard-left"):
                yield Static(" Worktrees / workspaces", classes="pane-heading")
                yield SelectList(self.saved, id="dashboard-branches", active=self.saved.pane == "left")
            with Vertical(id="dashboard-right"):
                yield Static(id="dashboard-commit-heading", classes="pane-heading")
                yield SelectList(
                    self.gait.ui_state.screen("S01-commits"), id="dashboard-commits", active=self.saved.pane == "right"
                )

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
    def listing(self) -> SelectList:
        return self.query_one("#dashboard-branches" if self.saved.pane == "left" else "#dashboard-commits", SelectList)

    @property
    def selected_checkout(self) -> CheckoutRow | None:
        selected = self.query_one("#dashboard-branches", SelectList).selected
        return next((row for row in self.checkout_rows() if selected and row.key == selected.key), None)

    @property
    def remote_selected(self) -> bool:
        row = self.selected_checkout
        return bool(row and row.branch and row.branch.remote)

    def binding_label(self, action: str, default: str) -> str:
        if action == "command('fetch')":
            return default if self.remote_selected else ""
        if self.remote_selected:
            return {
                "command('rebase')": "",
                "command('merge')": "merge",
                "fast_forward_or_fetch": "fast-forward",
            }.get(action, default)
        return default

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "command" and parameters == ("rebase",):
            return not self.remote_selected
        return True

    def checkout_rows(self) -> tuple[CheckoutRow, ...]:
        view = self.gait.view
        incoming = view.incoming_main
        if incoming:
            return (incoming, *(row for row in view.rows if row.key != incoming.key))
        return view.rows

    async def refresh_rows(self) -> None:
        banner = self.query_one("#resume-banner", Static)
        message = self.resume_banner()
        banner.update(message)
        banner.display = bool(message)
        rows = [
            Row(row.key, self.branch_label(row))
            for row in self.checkout_rows() if row.branch is not None or row.worktree is not None
        ]
        self.query_one("#dashboard-branches", SelectList).set_rows(rows)
        await self.refresh_commits()
        self.refresh_bindings()

    async def refresh_commits(self) -> None:
        view = self.gait.view
        checkout = self.selected_checkout
        heading = Text(" Recent commits")
        commits: list[Commit] = []
        in_main: set[str] = set()
        error_message = ""
        if checkout and checkout.head:
            color = MAIN if checkout.name == view.main_branch else BRANCH
            heading.append(" on ").append(checkout.name, style=color)
            try:
                commits = await view.repo.log(checkout.branch.ref if checkout.branch else checkout.head)
                if commits:
                    in_main = await self.gait.commits_in_main(commits, tip=commits[0].sha)
            except (CommandError, OSError) as error:
                error_message = str(error)
        if view is not self.gait.view or checkout != self.selected_checkout:
            return
        if error_message:
            self.reason(error_message)
        self.query_one("#dashboard-commit-heading", Static).update(heading)
        listing = self.query_one("#dashboard-commits", SelectList)
        previous = listing.saved.selection
        listing.set_rows([Row(commit.sha, commit_label(commit, dim=commit.sha in in_main)) for commit in commits])
        if listing.saved.selection != previous:
            listing.saved.scroll = 0
            listing.scroll_home(animate=False)

    async def on_mount(self) -> None:
        await self.refresh_rows()

    def on_screen_resume(self, event: ScreenResume) -> None:
        if self.is_mounted:
            self.call_next(self.refresh_rows)

    def branch_label(self, row: CheckoutRow) -> Text:
        view = self.gait.view
        label = column(shorten_branch(row.name, 16), 17, MAIN if row.name == view.main_branch else BRANCH)
        label.append_text(column(counts_text(row, view.main_branch), 10))
        label.append("✗ " if row.status and row.status.dirty else "  ", style=DANGER)
        label.append(shortest_path(row.worktree.path, view.primary) if row.worktree else "–")
        return label

    async def selection_changed(self) -> None:
        if self.saved.pane == "left":
            await self.refresh_commits()
        await super().selection_changed()

    async def action_pane(self, pane: str) -> None:
        if pane == "next":
            pane = "right" if self.saved.pane == "left" else "left"
        self.saved.pane = pane
        for name, condition in (("branches", pane == "left"), ("commits", pane == "right")):
            listing = self.query_one(f"#dashboard-{name}", SelectList)
            listing.active = condition
            listing.redraw()
        await super().selection_changed()

    async def action_open(self) -> None:
        if chosen := self.selected_checkout:
            if self.saved.pane == "left" and chosen == self.gait.view.incoming_main:
                await self.gait.show_main_upstream(self, chosen)
                return
            commit = self.listing.selected if self.saved.pane == "right" else None
            await self.gait.show_checkout_commits(chosen, commit.key if commit else None)

    def action_worktrees(self) -> None:
        from gait.ui.screens.worktrees import Worktrees

        self.gait.push_screen(Worktrees())

    async def action_fast_forward_or_fetch(self) -> None:
        await self.action_command("fast-forward" if self.remote_selected else "fetch")

    async def action_command(self, name: str) -> None:
        await self.gait.dashboard_action(name, self.selected_checkout, screen=self)
