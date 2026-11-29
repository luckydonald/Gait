"""S21 review and confirmation of selected message rewrites."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.widgets import Static

from gait.core.git.repo import Branch
from gait.core.rewrite import rename_commits
from gait.core.shorten import shorten_branch
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.screens.base import ListScreen
from gait.ui.screens.scrolling import ScrollScreen
from gait.ui.theme import OPERATION, PASEO, SHA


class RenameReview(ScrollScreen):
    screen_id = "S21"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "rewrite", "rewrite…", key_display="⏎"),
        Binding("e", "edit_again", "edit again"),
        Binding("escape", "back", "cancel", key_display="esc"),
    ]

    def __init__(self, branch: Branch, original: dict[str, str], updated: dict[str, str], pushed: dict[str, tuple[str, ...]]) -> None:
        super().__init__()
        self.branch = branch
        self.original = original
        self.updated = updated
        self.pushed = pushed

    @property
    def changes(self) -> dict[str, str]:
        return {sha: message for sha, message in self.updated.items() if message != self.original[sha]}

    def contents(self) -> ComposeResult:
        with VerticalScroll(id="viewport"):
            yield Static(self.summary(), id="rename-preview")

    def summary(self) -> Text:
        text = Text(f" Rename {len(self.changes)} of {len(self.original)} commits on {self.branch.name}\n\n")
        for sha, original in self.original.items():
            text.append(f"   {sha[:7]}", style=SHA)
            if sha in self.changes:
                text.append("  " + original.partition("\n")[0] + "\n", style="dim")
                text.append("        →  " + self.updated[sha].partition("\n")[0] + "\n", style="bold")
            else:
                text.append("  unchanged\n", style="dim")
        text.append("\n   ✓ backup tag " + shorten_branch(f"bak/{self.branch.sha}", 15) + " first\n", style=PASEO)
        for sha in self.changes:
            if refs := self.pushed.get(sha):
                text.append(f"   ! {sha[:7]} is pushed to {', '.join(refs)}. A force-push is needed afterwards.\n", style=OPERATION)
        return text

    def action_rewrite(self) -> None:
        if not self.changes:
            self.reason("There are no changed commit messages.")
            return
        pushed = any(sha in self.pushed for sha in self.changes)
        title = "Rewrite pushed commits?" if pushed else "Rewrite commit messages?"
        warning = "\nA force-push is needed afterwards." if pushed else ""
        tag = shorten_branch(f"bak/{self.branch.sha}", 16)
        self.gait.push_screen(
            ConfirmDialog(title, f"Rewrite {len(self.changes)} commit message(s) after tagging {tag}.{warning}", "Rewrite", destructive=True),
            self.finish_rewrite,
        )

    async def finish_rewrite(self, accepted: bool | None) -> None:
        if not accepted:
            return
        try:
            tip, backup = await rename_commits(self.gait.view.repo, self.branch, self.changes)
        except (OSError, RuntimeError, ValueError) as error:
            self.reason(str(error))
            return
        self.gait.notify(f"Rewrote {len(self.changes)} message(s) at {tip[:8]}. Backup {shorten_branch(backup, 17)}.")
        await self.gait.refresh_repo(self.gait.view.repo)
        if isinstance(self.gait.screen, RenameReview):
            self.gait.pop_screen()
        if isinstance(self.gait.screen, ListScreen):
            branch = Branch(self.branch.ref, tip, self.branch.upstream)
            await self.gait.show_recent(branch, replace=True)

    async def action_edit_again(self) -> None:
        await self.gait.edit_rename(self, self.branch, self.original, self.updated, self.pushed)
