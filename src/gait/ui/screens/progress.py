"""S05 progress, pause requests and staged abort."""

from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.events import ScreenResume
from textual.widgets import Static
from textual.worker import Worker

from gait.core.commit_trailers import TrailerChoice, TrailerReview
from gait.core.git.repo import Commit
from gait.core.memory_markers import MemoryReview
from gait.core.replay_worktrees import DestinationMoved, DirtyCheckout
from gait.core.sequencer import RunControl, Sequencer
from gait.core.settings_sync import SettingsChoice, SettingsReview
from gait.core.shorten import shorten_branch
from gait.core.state import OperationState
from gait.core.transfer import advance_transfer
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.dialogs.memory_delete import MemoryDeleteDialog
from gait.ui.dialogs.settings_sync import SettingsSyncDialog
from gait.ui.dialogs.trailer_remove import TrailerRemoveDialog
from gait.ui.screens.base import GaitScreen
from gait.ui.theme import DANGER, OPERATION, PASEO, SHA, SPINNER
from gait.ui.widgets.chrome import BindingLabels, TitleBar


class Progress(BindingLabels, GaitScreen):
    screen_id = "S05"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("space", "pause", "pause after this commit", key_display="␣"),
        Binding("C", "continue_mode", "pause + continue mode", key_display="C"),
        Binding("A", "abort_run", "abort…", key_display="A"),
        Binding("c", "advance_conflict", "continue", show=False),
        Binding("d", "checkout_changes", "checkout changes", show=False),
        Binding("up", "scroll_lines(-3)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("down", "scroll_lines(3)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("pageup", "scroll_page(-1)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("pagedown", "scroll_page(1)", "scroll", key_display="↑↓/PgUp/PgDn"),
        Binding("end", "follow", "follow", key_display="End"),
    ]

    def __init__(self, state: OperationState, commits: tuple[Commit, ...], *, auto_run: bool = True) -> None:
        super().__init__()
        self.operation = state
        self.commits = {commit.sha: commit for commit in commits}
        self.auto_run = auto_run
        self.following = True
        self.control = RunControl(notify=self.record)
        self.run_worker_task: Worker[None] | None = None
        self.stopped_for_abort = False
        self.leave_after_pause = False
        self.open_conflicts: tuple[Path, ...] = ()
        self.failure = ""
        self.blocked_checkout: DirtyCheckout | None = None
        self.destination_moved: DestinationMoved | None = None
        self.showed_destination_move = False
        self.settings_review: SettingsReview | None = None
        self.showed_settings_review = False
        self.memory_review: MemoryReview | None = None
        self.showed_memory_review = False
        self.trailer_review: TrailerReview | None = None
        self.showed_trailer_review = False
        self.showed_checkout = False
        self.routed_conflict = False

    @property
    def viewport(self) -> VerticalScroll:
        return self.query_one("#progress-scroll", VerticalScroll)

    @property
    def running(self) -> bool:
        return self.run_worker_task is not None and not self.run_worker_task.is_finished

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if self.operation.kind == "merge" and action in {"pause", "scroll_lines", "scroll_page", "follow"}:
            return False
        return True

    def contents(self) -> ComposeResult:
        yield Static(id="progress-heading")
        with VerticalScroll(id="progress-scroll"):
            yield Static(id="progress-lines")

    def on_mount(self) -> None:
        self.update_progress()
        if self.saved.scroll:
            self.following = False
            self.call_after_refresh(self.viewport.scroll_to, y=self.saved.scroll, animate=False)
        if self.auto_run and self.operation.phase != "paused":
            self.launch()
        elif self.operation.phase == "conflict":
            self.run_worker(self.read_conflicts())

    async def read_conflicts(self) -> None:
        self.open_conflicts = await Sequencer(self.gait.view.repo).conflicts(self.operation)
        self.update_progress()

    def on_screen_resume(self, event: ScreenResume) -> None:
        if self.is_mounted:
            self.call_after_refresh(self.route_settled)

    def binding_label(self, action: str, default: str) -> str:
        if action == "pause" and self.operation.phase == "paused":
            return "resume"
        if action == "continue_mode" and self.operation.phase in {"paused", "conflict"}:
            return "continue mode"
        return default

    def launch(
        self, *, resume: bool = False, autostash: Path | None = None, settings_choice: SettingsChoice | None = None,
        confirm_memory: bool = False, trailer_choice: TrailerChoice | None = None,
    ) -> None:
        self.control.settings_choice = settings_choice
        self.control.confirm_memory = confirm_memory
        self.control.trailer_choice = trailer_choice
        self.trailer_review = None
        self.showed_trailer_review = False
        self.settings_review = None
        self.showed_settings_review = False
        self.memory_review = None
        self.showed_memory_review = False
        self.blocked_checkout = None
        self.destination_moved = None
        self.showed_destination_move = False
        self.showed_checkout = False
        self.clear_reason()
        self.run_worker_task = self.run_worker(self.perform(resume, autostash), group="operation", exclusive=True)

    async def perform(self, resume: bool, autostash: Path | None) -> None:
        try:
            repo = self.gait.view.repo
            if self.operation.kind == "patch":
                state = await advance_transfer(repo, self.control)
            else:
                state = await Sequencer(repo).advance(self.control, resume=resume, autostash=autostash)
            self.record(state)
            if state.phase == "conflict":
                await self.read_conflicts()
        except DirtyCheckout as error:
            self.blocked_checkout = error
        except DestinationMoved as error:
            self.destination_moved = error
        except SettingsReview as error:
            self.settings_review = error
        except MemoryReview as error:
            self.memory_review = error
        except TrailerReview as error:
            self.trailer_review = error
        except (OSError, RuntimeError, ValueError) as error:
            self.failure = str(error)
        self.route_settled()

    def route_settled(self) -> None:
        if self.stopped_for_abort or self.gait.screen is not self:
            return
        state = self.operation
        if self.destination_moved:
            self.reason(f"{self.destination_moved}\n c) retry")
            if not self.showed_destination_move:
                self.showed_destination_move = True
                self.gait.push_screen(
                    ConfirmDialog(
                        "Destination moved",
                        f"{self.destination_moved}\nReplay the resolved commits onto the new tip?",
                        "Replay",
                    ),
                    self.confirm_restack,
                )
        elif self.settings_review:
            self.reason("The AI tool settings sync needs your decision.\n c) review")
            if not self.showed_settings_review:
                self.showed_settings_review = True
                self.gait.push_screen(SettingsSyncDialog(self.settings_review.report), self.confirm_settings)
        elif self.memory_review:
            self.reason("A memory deletion needs your confirmation.\n c) review")
            if not self.showed_memory_review:
                self.showed_memory_review = True
                self.gait.push_screen(MemoryDeleteDialog(self.memory_review), self.confirm_deletion)
        elif self.trailer_review:
            self.reason("The commit message hook rejects some lines.\n c) review")
            if not self.showed_trailer_review:
                self.showed_trailer_review = True
                self.gait.push_screen(TrailerRemoveDialog(self.trailer_review), self.confirm_removal)
        elif self.blocked_checkout:
            self.reason(f"{self.blocked_checkout}\n d) checkout changes  c) retry")
            if not self.showed_checkout:
                self.action_checkout_changes()
        elif self.failure:
            self.gait.show_operation_result(state, self.failure, failed=True)
        elif state.phase == "completed":
            self.gait.show_operation_result(state, "")
        elif state.phase == "conflict" and state.mode == "continue":
            self.gait.leave_for_continue()
        elif self.leave_after_pause and state.phase in {"paused", "conflict"}:
            self.gait.leave_for_continue()
        elif state.phase == "conflict" and not self.routed_conflict:
            self.routed_conflict = True
            self.gait.run_worker(self.route_conflict(), group="routing", exclusive=True)

    async def route_conflict(self) -> None:
        self.routed_conflict = await self.gait.open_conflict(self.operation, replace=True, expected=self)

    async def confirm_restack(self, accepted: bool | None) -> None:
        if not accepted:
            return
        try:
            state = await Sequencer(self.gait.view.repo).restack()
        except (OSError, RuntimeError, ValueError) as error:
            self.reason(f"{error}\n c) retry")
            return
        self.gait.operation = state
        await self.gait.show_progress(state, replace=True)

    def confirm_settings(self, choice: SettingsChoice | None) -> None:
        if choice:
            self.launch(resume=True, settings_choice=choice)

    def confirm_deletion(self, confirmed: bool | None) -> None:
        if confirmed:
            self.launch(resume=True, confirm_memory=True)

    def confirm_removal(self, choice: TrailerChoice | None) -> None:
        if choice:
            self.launch(resume=True, trailer_choice=choice)

    def record(self, state: OperationState) -> None:
        self.operation = state
        self.gait.operation = state
        title = self.query_one(TitleBar)
        title.title_context = self.gait.title_context
        title.refresh()
        self.update_progress()

    def update_progress(self) -> None:
        state = self.operation
        total = len(state.commits) or 1
        if state.kind == "merge":
            heading = f" Merging {state.branch} into {state.destination}"
        else:
            verb = "Rebasing" if state.kind == "rebase" else "Cherry-picking"
            heading = f" {verb} {state.branch} onto {state.destination}"
        if state.phase == "paused":
            mode = "paused"
        elif state.phase == "conflict":
            mode = "conflicts"
        elif self.control.pause_after_commit:
            mode = "pause requested"
        else:
            mode = "following ↓" if self.following else "paused scrolling, End to follow"
        counter = min(total, state.index + (0 if state.phase in {"paused", "completed"} else 1))
        suffix = "" if state.kind == "merge" else f"{counter} / {total}    {mode}"
        heading = f"{heading}{' ' * max(3, self.size.width - len(heading) - len(suffix) - 1)}{suffix}\n"
        self.query_one("#progress-heading", Static).update(heading)

        text = Text().append("  ✓  backup tag     ", style=PASEO)
        text.append(shorten_branch(state.backup, 16), style=SHA)
        if state.kind == "merge":
            status = "✓" if state.index else SPINNER
            text.append(f"\n  {status}  merge          {len(state.commits)} commits of {state.branch} into {state.destination}")
        else:
            for index, sha in enumerate(state.commits):
                icon = checkpoint_icon(state, index)
                color = PASEO if icon == "✓" else DANGER if icon == "✗" else OPERATION
                commit = self.commits.get(sha)
                text.append(f"\n  {icon}", style=color)
                text.append(f"  {index + 1:>4}/{total}  ")
                text.append(commit.short if commit else sha[:7], style=SHA)
                if commit:
                    text.append(f"  {commit.subject}")
                self.append_notes(text, sha)
        if state.kind == "merge":
            self.append_notes(text, state.source_head)
        if state.phase == "conflict" and self.open_conflicts:
            text.append(f"\n\n  ✗ {len(self.open_conflicts)} files with conflicts", style=DANGER)
            for path in self.open_conflicts:
                text.append(f"\n    {path}")
            text.append("\n  c) continue after staging resolutions\n")
        self.query_one("#progress-lines", Static).update(text)
        self.refresh_bindings()
        if self.following:
            self.call_after_refresh(self.scroll_checkpoint)

    def append_notes(self, text: Text, sha: str) -> None:
        for path, appended in self.operation.prompt_notes.get(sha, {}).items():
            text.append(f"   {path} auto-merged, {appended} lines appended", style=f"dim {PASEO}")
        if synced := self.operation.settings_synced.get(sha):
            noun = "file" if len(synced) == 1 else "files"
            text.append(f"   settings synced, {len(synced)} {noun}", style=f"dim {PASEO}")
        if markers := self.operation.memory_markers.get(sha):
            noun = "marker" if len(markers) == 1 else "markers"
            text.append(f"   {len(markers)} memory deletion {noun} added", style=f"dim {PASEO}")
        if removed := self.operation.trailers_removed.get(sha):
            noun = "line" if len(removed) == 1 else "lines"
            text.append(f"   {len(removed)} trailer {noun} removed", style=f"dim {PASEO}")

    def scroll_checkpoint(self) -> None:
        if self.gait.screen is not self or not self.query("#progress-scroll"):
            return
        row = self.operation.index + 1
        height = self.viewport.scrollable_content_region.height
        self.viewport.scroll_to(y=max(0, row - height + 2), animate=False, immediate=True)

    def action_scroll_lines(self, lines: int) -> None:
        self.following = False
        self.viewport.scroll_relative(y=lines, animate=False, immediate=True)
        self.saved.scroll = int(self.viewport.scroll_y)
        self.update_progress()

    def action_scroll_page(self, direction: int) -> None:
        self.action_scroll_lines(direction * max(1, self.viewport.scrollable_content_region.height - 1))

    def action_follow(self) -> None:
        self.following = True
        self.saved.scroll = 0
        self.update_progress()

    def action_pause(self) -> None:
        if self.operation.phase == "paused" and not self.running:
            self.control.pause_after_commit = False
            self.launch(resume=True)
            return
        self.control.pause_after_commit = not self.control.pause_after_commit
        self.update_progress()

    def action_continue_mode(self) -> None:
        if self.operation.phase in {"paused", "conflict"} and not self.running:
            self.gait.leave_for_continue()
            return
        self.leave_after_pause = True
        self.control.pause_after_commit = True
        self.update_progress()

    def action_checkout_changes(self) -> None:
        if self.blocked_checkout:
            self.showed_checkout = True
            state = self.operation
            can_autostash = (
                state.kind == "rebase" and state.fast_forward_destination
                and state.phase == "finishing" and state.autostash is None
            )
            self.gait.show_checkout_changes(
                self, self.blocked_checkout, autostash=self.action_advance_conflict if can_autostash else None,
            )

    async def action_advance_conflict(self, autostash: Path | None = None) -> None:
        reviews = self.settings_review or self.memory_review or self.trailer_review
        blocked = self.blocked_checkout or self.destination_moved or reviews
        if not self.running and (self.operation.phase == "conflict" or blocked):
            self.launch(resume=True, autostash=autostash)

    def action_abort_run(self) -> None:
        self.gait.confirm_abort(self.finish_abort)

    async def finish_abort(self, accepted: bool | None) -> None:
        if not accepted:
            return
        self.stopped_for_abort = True
        self.control.pause_after_commit = True
        if self.run_worker_task and self.running:
            await self.run_worker_task.wait()
        await self.gait.run_abort()


def checkpoint_icon(state: OperationState, index: int) -> str:
    if index < state.index:
        return "✓"
    if index != state.index or state.phase == "paused":
        return " "
    return "✗" if state.phase == "conflict" else SPINNER
