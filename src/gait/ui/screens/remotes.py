"""S33 configured remotes, tracking counts, and remote commit history."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.events import ScreenResume
from textual.widgets import Static

from gait.core.git.repo import Branch
from gait.core.remotes import RemoteBranch, load_remote_branches
from gait.ui.screens.base import BACK, ListScreen
from gait.ui.theme import BRANCH, DANGER, MAIN, PASEO
from gait.ui.widgets.select_list import Row, SelectList


def remote_branch_label(remote: str, entry: RemoteBranch) -> Text:
    text = Text("  ").append(entry.branch.name.removeprefix(f"{remote}/"), style=BRANCH)
    if not entry.tracking:
        return text.append("   untracked", style="dim")
    for tracking in entry.tracking:
        text.append("   ").append(tracking.local, style=MAIN)
        text.append(f" ↓{tracking.incoming}", style=DANGER if tracking.incoming else "dim")
        text.append(f" ↑{tracking.outgoing}", style=PASEO if tracking.outgoing else "dim")
    return text


class Remotes(ListScreen):
    screen_id = "S33"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "open", "commits", key_display="⏎"),
        Binding("f", "fetch", "fetch --all"),
        Binding("p", "pull", "pull current branch"),
        BACK,
    ]

    def __init__(self) -> None:
        super().__init__()
        self.branches: dict[str, Branch] = {}

    def contents(self) -> ComposeResult:
        heading = Text(" Remotes").append("   ↓ incoming  ↑ outgoing", style="dim")
        yield Static(heading, classes="pane-heading")
        yield SelectList(self.saved, id="remote-branches")

    def on_screen_resume(self, event: ScreenResume) -> None:
        self.call_next(self.reload_remotes)

    async def reload_remotes(self) -> None:
        if self.gait.screen is not self:
            return
        try:
            remotes = await load_remote_branches(self.gait.view.repo)
        except (OSError, RuntimeError, ValueError):
            self.reason("Could not load remotes.")
            return
        rows: list[Row] = []
        branches: dict[str, Branch] = {}
        for remote in remotes:
            heading = Text(remote.name, style=MAIN).append(f"   {remote.fetch_url}", style="dim")
            rows.append(Row(f"remote:{remote.name}", heading, selectable=False))
            if not remote.branches:
                rows.append(Row(f"empty:{remote.name}", Text("  No fetched branches.", style="dim"), selectable=False))
            for entry in remote.branches:
                branch = entry.branch
                rows.append(Row(branch.ref, remote_branch_label(remote.name, entry)))
                branches[branch.ref] = branch
        if not rows:
            rows.append(Row("no-remotes", Text("No remotes configured.", style="dim"), selectable=False))
        self.branches = branches
        self.listing.set_rows(rows)

    async def action_open(self) -> None:
        if branch := self.branches.get(self.saved.selection or ""):
            await self.gait.show_commits(branch.ref, checkout_key=branch.ref)

    async def action_fetch(self) -> None:
        await self.gait.dashboard_action("fetch", None, screen=self)

    async def action_pull(self) -> None:
        await self.gait.dashboard_action("pull", None, screen=self)
