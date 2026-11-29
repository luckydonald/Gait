"""S05a preview of a rebase or merge before any Git changes."""

import asyncio
from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import Static

from gait.core.git.details import commit_details
from gait.core.git.runner import CommandError
from gait.core.operation import OperationPlan
from gait.core.prompt_merge import is_prompt_log
from gait.core.replay_apply import MERGE_MESSAGE
from gait.core.state import CommitEdit
from gait.ui.screens.base import BACK, ListScreen
from gait.ui.theme import BRANCH, MAIN, OPERATION, SHA
from gait.ui.widgets.chrome import BindingLabels
from gait.ui.widgets.select_list import Row, SelectList

START_ROW = "start"


class OperationPreview(BindingLabels, ListScreen):
    screen_id = "S05a"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "open", "edit message", key_display="⏎"),
        Binding("u", "undo_message", "undo edit"),
        Binding("s", "start", "start"),
        BACK,
    ]

    def __init__(self, plan: OperationPlan) -> None:
        super().__init__()
        self.plan = plan
        self.edits: dict[str, CommitEdit] = {}
        self.hints: dict[str, Path] = {}

    def contents(self) -> ComposeResult:
        plan = self.plan
        label = f" {plan.kind.capitalize()} {len(plan.commits)} commits of "
        title = Text(label).append(f"{plan.source.name} (branch)", style=BRANCH)
        title.append(" into " if plan.kind == "merge" else " onto ")
        title.append(f"{plan.destination.name} (main)\n", style=MAIN)
        yield Static(title)
        yield Static("    №  sha     message", classes="dim")
        yield SelectList(self.saved, id="preview-commits")

    def on_mount(self) -> None:
        self.refresh_rows()
        self.run_worker(self.calculate_hints(), exclusive=True)

    async def calculate_hints(self) -> None:
        repo = self.gait.view.repo
        try:
            fork = (await repo.git.text("merge-base", self.plan.source.sha, self.plan.destination.sha)).strip()
            changed = await repo.git.text("diff", "--name-only", "-z", fork, self.plan.destination.sha, "--")
            destination_paths = {Path(name) for name in changed.split("\0") if name and not is_prompt_log(Path(name))}
            if not destination_paths:
                return
            slots = asyncio.Semaphore(8)

            async def inspect(index: int) -> tuple[str, Path] | None:
                commit = self.plan.commits[index]
                async with slots:
                    details = await commit_details(repo, commit)
                for change in details.files:
                    if change.path in destination_paths:
                        return commit.sha, change.path
                return None

            found = await asyncio.gather(*(inspect(index) for index in range(len(self.plan.commits))))
        except CommandError:
            return
        self.hints = dict(item for item in found if item is not None)
        self.refresh_rows()

    def refresh_rows(self) -> None:
        rows: list[Row] = []
        for index, commit in enumerate(self.plan.commits, 1):
            text = Text(f"{index:>3}  ").append(commit.short, style=SHA)
            edit = self.edits.get(commit.sha)
            subject = edit.message.split("\n", 1)[0] if edit and edit.message is not None else commit.subject
            text.append(f"  {subject}")
            if edit:
                text.append("   ✎ message edited", style=OPERATION)
            if path := self.hints.get(commit.sha):
                text.append(f"   ! touches {path}, also changed on {self.plan.destination.name}", style=OPERATION)
            rows.append(Row(commit.sha, text))
        if self.plan.kind == "merge":
            rows.append(Row(MERGE_MESSAGE, Text("merge commit message").append(
                "   ✎ message edited" if MERGE_MESSAGE in self.edits else "", style=OPERATION,
            )))
        rows.append(Row(START_ROW, Text("➤ Continue", style="bold")))
        if self.plan.kind == "merge" and (self.saved.selection not in {MERGE_MESSAGE, START_ROW}):
            self.saved.selection = MERGE_MESSAGE
        self.listing.set_rows(rows)
        self.refresh_bindings()

    def binding_label(self, action: str, default: str) -> str:
        if action == "open" and self.saved.selection == START_ROW:
            return "continue"
        return default

    async def action_move(self, offset: int) -> None:
        if self.plan.kind == "merge":
            self.listing.go(len(self.listing.rows) - (1 if offset > 0 else 2))
            await self.selection_changed()
        else:
            await super().action_move(offset)

    async def action_open(self) -> None:
        selection = self.saved.selection
        if selection == START_ROW:
            await self.action_start()
        elif selection:
            await self.gait.preview_message(self, selection)

    def action_undo_message(self) -> None:
        if self.saved.selection and self.edits.pop(self.saved.selection, None):
            self.refresh_rows()
        else:
            self.reason("There is no edit to undo on this row.")

    async def action_start(self) -> None:
        await self.gait.start_operation(self, self.plan, self.edits)
