"""S24 incoming commits and pull strategy selector."""

from typing import ClassVar, cast

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import Static

from gait.core.git.repo import Commit
from gait.core.pull import PullPreview, PullStrategy
from gait.ui.screens.base import ListScreen
from gait.ui.theme import MAIN, SHA
from gait.ui.widgets.select_list import Row, SelectList


class PullScreen(ListScreen):
    screen_id = "S24"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("up", "move(-1)", "strategy", key_display="↑↓"),
        Binding("down", "move(1)", "strategy", key_display="↑↓"),
        Binding("enter", "pull", "pull", key_display="⏎"),
        Binding("escape", "back", "cancel", key_display="esc"),
    ]

    def __init__(self, preview: PullPreview) -> None:
        super().__init__()
        self.preview = preview

    def contents(self) -> ComposeResult:
        upstream, local = self.preview.upstream.name, self.preview.local.name
        head = Text(" git pull   ").append(upstream, style=MAIN).append(" → ").append(local, style=MAIN)
        yield Static(head.append("\n"), classes="pane-heading")
        yield Static(self.commits_summary(), classes="pane-heading")
        yield SelectList(self.saved, id="pull-strategies")
        yield Static(
            "\n   ai/prompt.md auto-resolve applies, other conflicts go to the conflict resolve mode.",
            classes="pane-heading dim",
        )

    def commits_summary(self) -> Text:
        text = Text()
        for label, commits in (("incoming", self.preview.incoming), ("local", self.preview.outgoing)):
            count = len(commits)
            text.append(f"   {label:>8}   {count} {'commit' if count == 1 else 'commits':<7} ")
            for index, commit in enumerate(commits[:3]):
                if index:
                    text.append(" " * 25)
                self.append_commit(text, commit)
            if not commits:
                text.append("\n")
            if count > 3:
                text.append(f"{' ' * 25}… {count - 3} more\n", style="dim")
        return text.append("\n")

    @staticmethod
    def append_commit(text: Text, commit: Commit) -> None:
        text.append(commit.short, style=SHA).append(f"  {commit.subject}\n")

    def on_mount(self) -> None:
        upstream = self.preview.upstream.name
        self.listing.set_rows([
            Row("rebase", Text("Rebase local commits onto ").append(upstream, style=MAIN)),
            Row("merge", Text("Merge ").append(upstream, style=MAIN)),
            Row("ff-only", Text("Fast-forward only", style="dim" if self.preview.divergence else "")),
        ])
        if self.preview.divergence:
            self.reason(self.preview.divergence)

    async def action_pull(self) -> None:
        selected = self.listing.selected
        if selected:
            await self.gait.run_pull(self, self.preview, cast(PullStrategy, selected.key))
