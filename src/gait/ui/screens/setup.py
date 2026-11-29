"""S03 operation setup with branch pickers and a preview of the Git steps."""

from collections.abc import Callable
from typing import ClassVar, Literal

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.events import Resize, ScreenResume
from textual.widgets import Static

from gait.core.git.repo import Branch
from gait.core.git.runner import CommandError
from gait.core.operation import OperationError, OperationPlan, prepare_operation
from gait.core.shorten import shorten_branch
from gait.ui.dialogs.picker import PickerDialog
from gait.ui.screens.base import ListScreen
from gait.ui.screens.preview import OperationPreview
from gait.ui.theme import BRANCH, MAIN, OPERATION, PASEO, SHA
from gait.ui.widgets.chrome import BindingLabels
from gait.ui.widgets.select_list import Row, SelectList

type SetupKind = Literal["rebase", "merge"]


class SetupControls(Vertical):
    def __init__(self, fit_choices: Callable[[], None]) -> None:
        super().__init__(id="setup-controls")
        self.fit_choices = fit_choices

    def on_resize(self, event: Resize) -> None:
        self.call_after_refresh(self.fit_choices)


class OperationSetup(BindingLabels, ListScreen):
    screen_id = "S03"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "enter_row", "start", key_display="⏎"),
        Binding("s", "preview", "start"),
        Binding("tab", "switch_kind", "rebase/merge", key_display="tab"),
        Binding("left,right", "conflict_mode", "conflict mode", key_display="←→"),
        Binding("f", "fetch", "fetch"),
        Binding("escape", "back", "cancel", key_display="esc"),
    ]

    def __init__(
        self, kind: SetupKind, source: Branch, destination: Branch, *,
        fast_forward_destination: bool = True, fixed_branches: bool = False,
    ) -> None:
        super().__init__()
        self.kind: SetupKind = kind
        self.source = source
        self.destination = destination
        self.fast_forward_destination = fast_forward_destination
        self.fixed_branches = fixed_branches
        self.plan: OperationPlan | None = None

    def contents(self) -> ComposeResult:
        with Horizontal(id="setup-panes"):
            with SetupControls(self.fit_choices):
                yield Static(id="setup-heading", classes="pane-heading")
                yield SelectList(self.saved, id="setup-choices")
                yield Static(id="setup-warning")
            with Vertical(id="setup-preview"):
                yield Static(" Steps preview\n", classes="pane-heading")
                yield Static(id="setup-steps")

    async def on_mount(self) -> None:
        if self.saved.selection is None:
            self.saved.selection = "start"
        await self.update_preview()

    def on_screen_resume(self, event: ScreenResume) -> None:
        if self.is_mounted:
            branches = {row.branch.ref: row.branch for row in self.gait.view.rows if row.branch}
            self.source = branches.get(self.source.ref, self.source)
            self.destination = branches.get(self.destination.ref, self.destination)
            self.call_after_refresh(self.update_preview)

    def binding_label(self, action: str, default: str) -> str:
        if action != "enter_row":
            return default
        return {"source": "change branch", "destination": "change main"}.get(self.saved.selection or "", self.kind)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return not (self.fixed_branches and action == "switch_kind")

    async def update_preview(self) -> None:
        view = self.gait.view
        conflict_mode = self.gait.ui_state.conflict_mode
        self.query_one("#setup-heading", Static).update(
            " Rebase + fast-forward\n" if self.kind == "rebase" and self.fast_forward_destination else f" {self.kind.capitalize()}\n"
        )
        is_main = view.main_branch == self.destination.name
        source_label = "Branch to rebase " if self.fixed_branches and self.kind == "rebase" else "Branch to merge  "
        rows = [
            Row("source", Text(source_label).append(f"{self.source.name} (branch)", style=BRANCH), not self.fixed_branches),
            Row("destination", Text("Main branch      " if is_main else "Destination      ").append(
                f"{self.destination.name} ({'main' if is_main else 'destination'})", style=MAIN,
            ), not self.fixed_branches),
            Row("tip", Text("Target tip       ").append(self.destination.name, style=MAIN)
                .append(" @ ").append(self.destination.sha[:7], style=SHA), False),
        ]
        self.plan = None
        warning = Text()
        try:
            self.plan = await prepare_operation(
                view.repo, self.kind, self.source, self.destination, conflict_mode,
                fast_forward_destination=self.fast_forward_destination,
            )
        except (CommandError, OperationError) as error:
            warning.append(f" ! {error}\n", style=OPERATION)
        if self.destination.upstream:
            upstream = next(
                (row.branch for row in view.rows if row.branch and row.branch.ref == self.destination.upstream), None,
            )
            if upstream:
                counts = await view.repo.ahead_behind(self.destination.sha, upstream.sha)
                if counts.behind:
                    rows.append(Row(
                        "behind", Text(f"! Target is behind its remote by {counts.behind} commit(s)", style=OPERATION), False,
                    ))

        mode = (
            "(•) direct editor  ( ) exit, fix, gait continue"
            if conflict_mode == "direct" else "( ) direct editor  (•) exit, fix, gait continue"
        )
        rows.extend([
            Row("spacing", Text(), False),
            Row("on-conflicts", Text("On conflicts"), False),
            Row("mode", Text(mode), False),
            Row("start", Text(f"➤ Start {self.kind}", style="bold")),
        ])
        self.listing.set_rows(rows)
        row = next((row for row in view.rows if row.branch and row.branch.ref == self.source.ref), None)
        if row and row.workspace and view.overview:
            agents = view.overview.agents_in(row.workspace)
            running = sum(agent.status == "running" for agent in agents)
            if running:
                warning.append(f'\n\n ! {running} agents running in workspace "{row.workspace.title}"', style=OPERATION)
        self.query_one("#setup-warning", Static).update(warning)
        self.query_one("#setup-steps", Static).update(self.steps())
        self.refresh_bindings()
        self.call_after_refresh(self.fit_choices)

    def fit_choices(self) -> None:
        if not self.is_current:
            return
        pane = self.query_one(SetupControls)
        heading = self.query_one("#setup-heading", Static)
        warning = self.query_one("#setup-warning", Static)
        self.listing.styles.max_height = max(3, pane.content_region.height - heading.size.height - warning.size.height)

    def steps(self) -> Text:
        backup_sha = self.source.sha if self.kind == "rebase" else self.destination.sha
        backup = shorten_branch(f"bak/{backup_sha}", 13)
        text = Text(" 1  Backup tag  ").append(backup, style=SHA)
        if self.kind == "merge":
            text.append("\n 2  Merge the branch into main")
        else:
            count = len(self.plan.commits) if self.plan is not None else 0
            text.append(f"\n 2  Rebase {count} commits onto {self.destination.name}")
        text.append("\n    ai/prompt.md auto-resolves", style=PASEO)
        if self.kind == "rebase" and self.fast_forward_destination:
            text.append("\n 3  Fast-forward main (ff-only)\n 4  Cleanup, one action at a time")
        elif self.fast_forward_destination:
            text.append("\n 3  Cleanup, one action at a time")
        return text

    async def action_enter_row(self) -> None:
        if self.saved.selection in {"source", "destination"}:
            await self.choose_branch(self.saved.selection == "source")
        else:
            await self.action_preview()

    async def choose_branch(self, source: bool) -> None:
        all_branches = await self.gait.view.repo.branches()
        choices = [
            (branch, Text(
                f"{branch.name} ({'branch' if source else 'main' if branch.name == self.gait.view.main_branch else 'destination'})",
                style=BRANCH if source else MAIN,
            ))
            for branch in all_branches
            if branch.ref != (self.destination if source else self.source).ref
            and (source or not branch.remote)
        ]
        if not choices:
            self.reason("No other branch is available.")
            return
        title = "Choose branch to merge" if source else "Choose main branch"
        self.gait.push_screen(
            PickerDialog(title, choices, self.source if source else self.destination),
            self.set_source if source else self.set_destination,
        )

    async def set_source(self, branch: Branch | None) -> None:
        if branch is not None:
            self.source = branch
            await self.update_preview()

    async def set_destination(self, branch: Branch | None) -> None:
        if branch is not None:
            self.destination = branch
            await self.update_preview()

    async def action_switch_kind(self) -> None:
        self.kind = "merge" if self.kind == "rebase" else "rebase"
        await self.update_preview()

    async def action_conflict_mode(self) -> None:
        self.gait.toggle_conflict_mode()
        await self.update_preview()

    async def action_preview(self) -> None:
        if self.plan is None:
            self.reason("Choose a valid source and destination before starting.")
            return
        self.gait.push_screen(OperationPreview(self.plan))

    async def action_fetch(self) -> None:
        await self.gait.dashboard_action("fetch", None, screen=self)
