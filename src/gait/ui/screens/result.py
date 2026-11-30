"""S26 operation completion and failure summaries."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Center, Middle, Vertical
from textual.widgets import Static

from gait.core.shorten import shorten_branch
from gait.core.state import OperationState
from gait.ui.screens.base import GaitScreen
from gait.ui.theme import DANGER, PASEO
from gait.ui.widgets.chrome import BindingLabels


class OperationResult(BindingLabels, GaitScreen):
    screen_id = "S26"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "cleanup", "continue to cleanup", key_display="⏎"),
        Binding("p", "push_result", "push"),
        Binding("escape", "back", "menu", key_display="esc"),
    ]

    def __init__(self, state: OperationState | None, message: str, *, failed: bool = False, aborted: bool = False) -> None:
        super().__init__()
        self.operation = state
        self.message = message
        self.failed = failed
        self.aborted = aborted

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        state = self.operation
        if action == "cleanup" and state and (state.kind in {"patch", "cherry-pick"} or not state.fast_forward_destination):
            return False
        if action == "push_result" and state and state.kind == "patch" and not state.push_remote:
            return False
        if action in {"cleanup", "push_result"} and (self.failed or self.aborted or state is None or state.adopted):
            return False
        return True

    def binding_label(self, action: str, default: str) -> str:
        if action == "push_result" and self.operation:
            state = self.operation
            branch = state.branch if state.kind == "rebase" and not state.fast_forward_destination else state.destination
            verb = "force push" if state.kind == "rebase" and state.push_remote else "push"
            return f"{verb} {branch}"
        return default

    def contents(self) -> ComposeResult:
        style = "failure" if self.failed or self.aborted else "success"
        frame = Vertical(classes=f"result-frame {style}")
        frame.border_title = "Aborted" if self.aborted else "Operation stopped" if self.failed else "Done"
        with Middle(), Center(), frame:
            yield Static(self.summary())

    def summary(self) -> Text:
        if self.failed or self.aborted:
            message = self.message
            if self.aborted:
                headline, newline, notice = message.partition("\n")
                prefix, separator, tag = headline.partition(" from bak/")
                if separator:
                    message = f"{prefix} from {shorten_branch('bak/' + tag.removesuffix('.'), 16)}.{newline}{notice}"
            return Text(f" ✗ {message}", style=DANGER)
        state = self.operation
        if state is None:
            return Text(f" ✓ {self.message}", style=PASEO)
        text = Text()
        if state.adopted:
            text.append(f" ✓ Git {state.kind} completed at {state.result_head[:8]}")
            if state.settings_synced:
                text.append(f"\n ✓ AI tool settings synced in {len(state.settings_synced)} commit(s)")
            if state.memory_markers:
                text.append(f"\n ✓ memory deletion markers added in {len(state.memory_markers)} commit(s)")
            if state.trailers_removed:
                text.append(f"\n ✓ trailer lines removed from {len(state.trailers_removed)} commit message(s)")
            return text
        if state.kind == "rebase":
            count = len(state.commits)
            text.append(f" ✓ {state.branch} rebased onto {state.destination} ({count} {'commit' if count == 1 else 'commits'})\n")
            if state.destination_moved:
                text.append(f" ✓ {state.destination} fast-forwarded {state.destination_head[:7]} → {state.result_head[:7]}\n")
            elif state.fast_forward_destination:
                text.append(f" ✓ {state.destination} already contains {state.result_head[:7]}\n")
        else:
            text.append(f" ✓ {state.branch} {'merged' if state.kind == 'merge' else 'cherry-picked'} into {state.destination}\n")
        if state.prompt_notes:
            paths = ", ".join(sorted({path for notes in state.prompt_notes.values() for path in notes})) or "ai/prompt.md"
            text.append(f" ✓ {paths} auto-merged in {len(state.prompt_notes)} commit(s)\n")
        if state.settings_synced:
            text.append(f" ✓ AI tool settings synced in {len(state.settings_synced)} commit(s)\n")
        if state.memory_markers:
            text.append(f" ✓ memory deletion markers added in {len(state.memory_markers)} commit(s)\n")
        if state.trailers_removed:
            text.append(f" ✓ trailer lines removed from {len(state.trailers_removed)} commit message(s)\n")
        if state.manual_conflicts:
            text.append(f" ✓ {len(state.manual_conflicts)} conflict step(s) resolved manually\n")
        if stash := state.autostash:
            icon, style = ("!", DANGER) if stash.warning else ("✓", PASEO)
            text.append(f" {icon} {stash.notice}\n", style=style)
        text.append(f" ✓ backup: {shorten_branch(state.backup, 16)}", style=PASEO)
        return text

    def action_back(self) -> None:
        self.gait.run_worker(self.gait.menu(), group="routing", exclusive=True)

    async def action_cleanup(self) -> None:
        if self.operation:
            await self.gait.result_cleanup(self, self.operation)

    def action_push_result(self) -> None:
        if self.operation:
            self.gait.confirm_push(self.operation)
