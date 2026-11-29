"""S25 selective cleanup after a successful Git operation."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import Static

from gait.core.cleanup import Cleanup
from gait.core.shorten import shortest_path
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.screens.base import GaitScreen
from gait.ui.theme import BRANCH, DANGER, MAIN, OPERATION, PASEO, SPINNER
from gait.ui.widgets.chrome import BindingLabels


class CleanupScreen(BindingLabels, GaitScreen):
    screen_id = "S25"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter,y", "confirm_step", "confirm", key_display="⏎/y"),
        Binding("a", "auto_all", "auto all"),
        Binding("n", "skip", "skip"),
        Binding("q,escape", "stop", "stop cleanup", key_display="q/esc"),
    ]

    def __init__(self, cleanup: Cleanup) -> None:
        super().__init__()
        self.cleanup = cleanup
        self.index = 0
        self.completed = ["skipped" if step.skip else "" for step in cleanup.steps]
        self.dirty: tuple[str, ...] = ()
        self.running = False

    def contents(self) -> ComposeResult:
        title = Text(" Branch cleanup   ").append(self.cleanup.branch.name, style=BRANCH)
        title.append("  (fully merged into ").append(self.cleanup.destination.name, style=MAIN).append(" ✓)\n")
        yield Static(title)
        yield Static(id="cleanup-steps")

    async def on_mount(self) -> None:
        self.dirty = tuple(str(path) for path in await self.cleanup.dirty_paths())
        self.show_next()

    def binding_label(self, action: str, default: str) -> str:
        if action == "confirm_step":
            return self.cleanup.steps[self.index].action if self.index < len(self.completed) else "return to menu"
        return default

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if self.running and action in {"confirm_step", "auto_all", "skip", "stop"}:
            return None
        if action == "auto_all" and self.index == len(self.completed):
            return False
        return True

    def show_next(self) -> None:
        while self.index < len(self.completed) and self.completed[self.index]:
            self.index += 1
        text = Text()
        for index, step in enumerate(self.cleanup.steps):
            result = self.completed[index]
            active = index == self.index
            running = active and self.running
            marker = SPINNER if running else "•" if active else "✓" if result == "done" else " "
            heading = step.heading
            if self.cleanup.worktree and step.action == "remove worktree":
                heading = "Remove Git worktree " + shortest_path(self.cleanup.worktree.path, self.cleanup.repo.root)
            details = step.details
            style = "bold" if active else "dim" if result == "skipped" else PASEO if result == "done" else ""
            if self.cleanup.may_remove_checkout(step.action) and self.dirty and not result:
                details = "! Uncommitted paths would be deleted: " + ", ".join(self.dirty)
                style = f"{style} {DANGER}".strip()
            heading_style = f"bold {OPERATION}" if running else style
            text.append(f" {marker} {index + 1}/{len(self.completed)}  {heading}" + ("  skipped" if result == "skipped" else "") + "\n", style=heading_style)
            text.append(f"        {details}\n\n", style=style if result == "skipped" or DANGER in style else "dim")
        self.query_one("#cleanup-steps", Static).update(text)
        self.refresh_bindings()

    def action_confirm_step(self) -> None:
        if self.index == len(self.completed):
            self.action_stop()
            return
        self.start()

    def action_auto_all(self) -> None:
        self.start(auto=True)

    def start(self, *, auto: bool = False, force: bool = False) -> None:
        self.clear_reason()
        self.running = True
        self.show_next()
        self.run_worker(self.run_steps(auto=auto, force=force), group="cleanup")

    async def run_steps(self, *, auto: bool, force: bool) -> None:
        try:
            while self.index < len(self.completed):
                if not await self.run_step(auto=auto, force=force):
                    return
                if not auto:
                    return
                force = False
                self.show_next()
        except (OSError, RuntimeError, ValueError, TimeoutError) as error:
            self.reason(str(error))
        finally:
            self.running = False
            self.show_next()

    async def run_step(self, *, auto: bool, force: bool) -> bool:
        step = self.cleanup.steps[self.index]
        if not force and self.cleanup.may_remove_checkout(step.action):
            self.dirty = tuple(str(path) for path in await self.cleanup.dirty_paths())
            if self.dirty:
                message = "The worktree contains uncommitted paths. Removing it will delete them.\n\n" + "\n".join(self.dirty)

                def confirm_dirty(accepted: bool | None) -> None:
                    if accepted:
                        self.start(auto=auto, force=True)

                self.gait.push_screen(ConfirmDialog("Remove dirty worktree?", message, "Remove", destructive=True), confirm_dirty)
                return False
        applied = await self.cleanup.perform(step.action, force=force)
        self.completed[self.index] = "done" if applied else "skipped"
        if step.action == "remove state" and applied:
            self.gait.operation = None
        return True

    def action_skip(self) -> None:
        if self.index < len(self.completed):
            self.completed[self.index] = "skipped"
            self.show_next()

    def action_stop(self) -> None:
        repo = self.gait.view.repo
        self.gait.run_worker(self.gait.menu(repo if repo.root.exists() else self.cleanup.repo), group="routing", exclusive=True)
