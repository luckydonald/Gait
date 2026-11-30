"""Gait's Textual application and screen routing."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from shutil import which
from subprocess import CalledProcessError
from typing import ClassVar

from pydantic import ValidationError
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.events import Event, Key
from textual.widgets import Static

from gait.core.abort import abort_operation
from gait.core.adopt import adopt_operation
from gait.core.base_update import BaseDirection, inspect_base
from gait.core.cleanup import prepare_cleanup
from gait.core.conflicts.models import Choice
from gait.core.conflicts.review import Review, review_conflict
from gait.core.conflicts.session import ConflictSession
from gait.core.continuation import continue_operation, files_digest, operation_repo, prepare_handoff
from gait.core.fetch import FetchReport
from gait.core.git.details import CommitDetails, commit_details, commit_patch
from gait.core.git.repo import Branch, Commit, Repository
from gait.core.git.runner import CommandError
from gait.core.commit_trailers import TrailerChoice, TrailerReview
from gait.core.memory_markers import MemoryReview
from gait.core.replay_worktrees import FAST_FORWARD_DESTINATION, DestinationMoved, DirtyCheckout, operation_checkout
from gait.core.operation import OperationError, OperationPlan
from gait.core.pull import (
    PullPreview, PullStrategy, compare_upstream, fast_forward_pull, overwrite_upstream, prepare_pull, pull_operation,
    push_with_lease,
)
from gait.core.repositories import remember_repository, resolved_path
from gait.core.sequencer import Sequencer
from gait.core.settings_sync import SettingsChoice, SettingsReview
from gait.core.editing.excerpt import Scratch
from gait.core.editing.rename_file import parse_rename, render_rename
from gait.core.rewrite import initial_messages, pushed_commits
from gait.core.transfer import push_transfer, start_transfer, transfer_source
from gait.core.shorten import shorten_branch
from gait.core.state import CommitEdit, OperationState, StateStore, UiState, atomic_write
from gait.output.continue_text import handoff, save_handoff
from gait.ui import editing
from gait.ui.dialogs.base_direction import BaseDirectionDialog
from gait.ui.dialogs.cherry import CherryDialog, CherryRequest
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.dialogs.help import HelpDialog
from gait.ui.dialogs.memory_delete import MemoryDeleteDialog
from gait.ui.dialogs.resume import ResumeAction, ResumeDialog
from gait.ui.dialogs.settings_sync import SettingsSyncDialog
from gait.ui.dialogs.trailer_remove import TrailerRemoveDialog
from gait.ui.dialogs.whole_file import WholeFilePicker
from gait.ui.screens.base import HELP, QUIT, GaitScreen
from gait.ui.screens.browser import FileBrowser
from gait.ui.screens.conflict import ConflictOverview
from gait.ui.screens.checkout_changes import CheckoutChanges
from gait.ui.screens.cleanup import CleanupScreen
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.fetch import FetchScreen
from gait.ui.screens.history import CommitFiles, CommitList, CommitReview, PatchView
from gait.ui.screens.editor import EditJob, EditorWatch
from gait.ui.screens.hunks import HunkView
from gait.ui.screens.original import OriginalDiff
from gait.ui.screens.preview import OperationPreview
from gait.ui.screens.progress import Progress
from gait.ui.screens.pull import PullScreen
from gait.ui.screens.recent import RecentCommits
from gait.ui.screens.remotes import Remotes
from gait.ui.screens.rename import RenameReview
from gait.ui.screens.repository_view import CheckoutRow, RepositoryView, load_repository_view
from gait.ui.screens.result import OperationResult
from gait.ui.screens.setup import OperationSetup, SetupKind
from gait.ui.screens.worktrees import Worktrees
from gait.ui.theme import ahead_behind_text
from gait.ui.widgets.chrome import KeyFooter, TitleBar, TitleContext

SINGLE_PANE_BELOW = 40


class GaitApp(App[None]):
    CSS_PATH = "gait.tcss"
    TITLE = "Gait"
    BINDINGS: ClassVar[list[BindingType]] = [
        HELP, QUIT, Binding("ctrl+c", "interrupt", show=False, priority=True),
    ]

    def __init__(self, path: Path, *, resume_prompt: bool = False, resolve: bool = False, cleanup_branch: str | None = None) -> None:
        super().__init__()
        self.checkout = path.resolve()
        self.repository_view: RepositoryView | None = None
        self.store: StateStore | None = None
        self.operation: OperationState | None = None
        self.ui_state = UiState()
        self.exit_message = ""
        self.exit_output: Text | None = None
        self.resume_prompt = resume_prompt
        self.request_resolve = resolve
        self.cleanup_branch = cleanup_branch
        self.handoff_pending = False
        self.transfer_origin: Repository | None = None

    @property
    def view(self) -> RepositoryView:
        assert self.repository_view is not None
        return self.repository_view

    @property
    def active_operation(self) -> OperationState | None:
        return self.operation if self.operation is not None and self.operation.phase != "completed" else None

    @property
    def title_context(self) -> TitleContext:
        view = self.repository_view
        if view is None:
            return TitleContext(self.checkout, paseo="paseo ✓" if which("paseo") else "")
        status = view.status
        root = view.repo.root
        checkout = "⌂ main checkout" if root == view.primary else f"⌂ worktree {root.name}"
        branch = status.branch or (status.head[:8] if status.head else "HEAD")
        role = "main" if branch == view.main_branch else "branch"
        counts = Text()
        if status.counts and status.upstream:
            counts = ahead_behind_text(status.counts).append(" " + status.upstream.split("/")[0])
        space = view.overview.workspace_at(root) if view.overview else None
        paseo = f"paseo {space.title} ✓" if space else ("paseo ✓" if view.paseo else "")
        operation = self.active_operation
        mode = ""
        if operation:
            progress = ""
            if operation.kind != "merge" and operation.commits:
                offset = 0 if operation.phase == "paused" else 1
                progress = f" {min(operation.index + offset, len(operation.commits))}/{len(operation.commits)}"
            verb = "CHERRY-PICK" if operation.kind == "patch" else operation.kind.upper()
            mode = f"{verb}{progress} {operation.branch} → {operation.destination}"
        return TitleContext(view.primary, checkout, branch, role, counts, paseo, mode)

    def compose(self) -> ComposeResult:
        yield TitleBar(self.title_context)
        yield Static(id="screen-body")
        yield KeyFooter()

    async def on_mount(self) -> None:
        try:
            repo = await Repository.open(self.checkout)
        except (CommandError, OSError):
            return
        self.store = StateStore(repo)
        startup_warning = ""
        try:
            self.ui_state = self.store.load_ui()
            self.operation = self.store.load_operation()
        except (OSError, ValidationError) as error:
            startup_warning = f"Could not read Gait state: {error}"
        await self.refresh_repo(repo)
        remember_repository(self.view.primary)
        screen = Dashboard()
        await self.push_screen(screen)
        if startup_warning:
            screen.reason(startup_warning)
        elif self.cleanup_branch:
            await self.show_cleanup(screen, self.cleanup_branch)
        elif self.resume_prompt and self.operation is not None and self.operation.phase == "completed" and not self.request_resolve:
            self.show_operation_result(self.operation, "")
        elif self.resume_prompt and self.active_operation is not None:
            await self.show_resume_prompt(self.active_operation)
        elif self.request_resolve and self.view.adopted is not None:
            await self.dashboard_action("resume", None, screen=screen)
        elif self.request_resolve:
            screen.reason("No operation is in progress.")

    async def switch_repository(self, screen: Dashboard, value: str) -> None:
        if self.screen is not screen or screen.focus_level != 0:
            return
        if "://" in value or value.startswith("git@"):
            screen.reason("Enter a local Git repository path. URLs are unavailable here.")
            return
        path = resolved_path(Path(value))
        if path is None or not path.is_dir():
            screen.reason(f"No Git repository at {value}.")
            return
        try:
            repo = await Repository.open(path)
            if self.screen is not screen or screen.focus_level != 0:
                return
            if repo.common_dir == self.view.repo.common_dir:
                await screen.leave_repositories()
                return
            view = await load_repository_view(repo)
            store = StateStore(repo)
            ui_state = store.load_ui()
            operation = store.load_operation()
            if self.screen is not screen or screen.focus_level != 0:
                return
            screen.save()
        except (OSError, RuntimeError, ValueError) as error:
            if self.screen is screen:
                screen.reason(f"Could not open repository at {path}: {error}")
            return

        self.checkout = repo.root
        self.repository_view = view
        self.store = store
        self.ui_state = ui_state
        self.operation = operation
        self.transfer_origin = None
        remember_repository(view.primary)
        self.switch_screen(Dashboard())  # pyright: ignore[reportUnknownMemberType]

    async def show_resume_prompt(self, state: OperationState) -> None:
        changed: list[str] = []
        if state.paused_at:
            latest = await files_digest(await operation_repo(self.view.repo, state))
            changed = sorted(path for path in latest.keys() | state.pause_files.keys() if latest.get(path) != state.pause_files.get(path))
        self.push_screen(ResumeDialog(state, changed), self.resume_answer)

    async def resume_answer(self, choice: ResumeAction | None) -> None:
        current = self.active_operation
        if current is None:
            return
        if choice == "resolve":
            if current.phase == "conflict":
                await self.open_conflict(current)
            else:
                await self.show_progress(current)
        elif choice == "abort":
            self.confirm_abort(self.abort_confirmed)
        elif choice == "check" and isinstance(self.screen, GaitScreen):
            await self.run_continue_check(self.screen)

    async def run_continue_check(
        self, screen: GaitScreen, settings_choice: SettingsChoice | None = None, *, confirm_memory: bool = False,
        trailer_choice: TrailerChoice | None = None,
    ) -> None:
        try:
            result = await continue_operation(
                self.view.repo, settings_choice, confirm_memory=confirm_memory, trailer_choice=trailer_choice,
            )
        except DestinationMoved:
            state = Sequencer(self.view.repo).active_state()
            self.operation = state
            await self.show_progress(state, replace=isinstance(screen, ConflictOverview))
            return
        except SettingsReview as review:
            self.operation = StateStore(self.view.repo).load_operation()

            async def decided(choice: SettingsChoice | None) -> None:
                if choice:
                    await self.run_continue_check(screen, choice)

            screen.reason("The AI tool settings sync needs your decision.")
            self.push_screen(SettingsSyncDialog(review.report), decided)
            return
        except MemoryReview as review:
            self.operation = StateStore(self.view.repo).load_operation()

            async def confirmed(accepted: bool | None) -> None:
                if accepted:
                    await self.run_continue_check(screen, confirm_memory=True)

            screen.reason("A memory deletion needs your confirmation.")
            self.push_screen(MemoryDeleteDialog(review), confirmed)
            return
        except TrailerReview as review:
            self.operation = StateStore(self.view.repo).load_operation()

            async def removal(choice: TrailerChoice | None) -> None:
                if choice:
                    await self.run_continue_check(screen, trailer_choice=choice)

            screen.reason("The commit message hook rejects some lines.")
            self.push_screen(TrailerRemoveDialog(review), removal)
            return
        except (OSError, RuntimeError, ValueError) as error:
            screen.reason(str(error))
            return
        self.operation = result.after
        if result.unresolved:
            if isinstance(screen, ConflictOverview) and screen.session.step == self.conflict_step(result.after):
                screen.session.state = result.after
                await screen.refresh_files()
                count = len(result.unresolved)
                noun = "file remains" if count == 1 else "files remain"
                screen.reason(f"{count} unresolved {noun}. Finish resolving before continuing.")
            else:
                await self.open_conflict(result.after, replace=isinstance(screen, ConflictOverview))
        else:
            self.show_operation_result(result.after, "")

    def conflict_step(self, state: OperationState) -> str:
        from gait.core.continuation import pending_sha

        return pending_sha(state)

    async def refresh_repo(self, repo: Repository) -> None:
        self.repository_view = await load_repository_view(repo)

    async def refresh_changed_checkout(self, checkout: CheckoutRow) -> None:
        repo = self.view.repo
        if checkout.branch:
            try:
                head = await repo.resolve(checkout.branch.ref)
            except CommandError:
                head = None
            if head == checkout.head:
                return
        elif checkout.worktree:
            tree = next((item for item in await repo.worktrees() if item.path == checkout.worktree.path), None)
            if tree == checkout.worktree:
                return
        await self.refresh_repo(repo)

    def persist_ui(self) -> None:
        if self.store:
            self.store.save_ui(self.ui_state)

    def toggle_conflict_mode(self) -> None:
        self.ui_state.conflict_mode = "continue" if self.ui_state.conflict_mode == "direct" else "direct"
        self.persist_ui()

    @property
    def single_pane(self) -> bool:
        return self.size.width < SINGLE_PANE_BELOW

    def push_history(self, screen: CommitList | CommitReview | CommitFiles | PatchView | Worktrees) -> None:
        screen.narrow_history = self.single_pane
        self.push_screen(screen)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "split_history":
            return not self.single_pane
        return super().check_action(action, parameters)

    async def sync_history_layout(self) -> None:
        screen = self.screen
        if isinstance(screen, Dashboard):
            screen.call_later(screen.sync_layout)
        elif isinstance(screen, GaitScreen) and screen.narrow_history and not self.single_pane:
            screen.narrow_history = False
            await self.action_split_history()

    async def action_split_history(self) -> None:
        screen = self.screen
        if self.single_pane or not isinstance(screen, (Worktrees, CommitList, CommitReview, CommitFiles, PatchView)):
            return
        stack = self.screen_stack
        dashboard = next((item for item in reversed(stack) if isinstance(item, Dashboard)), None)
        if dashboard is None:
            screen.reason("The main screen is unavailable.")
            return
        try:
            if isinstance(screen, Worktrees):
                checkout = next((row for row in dashboard.checkout_rows() if row.key == screen.saved.selection), None)
                checkout = await self.validate_split_checkout(dashboard, checkout)
                if checkout is None:
                    screen.reason("The selected worktree is unavailable in the split view.")
                    return
                await dashboard.restore_drill(checkout, 1)
            elif not await self.restore_history_position(dashboard, screen):
                return
        except (CommandError, OSError) as error:
            screen.reason(str(error))
            return
        if self.screen is screen:
            with self.batch_update():
                while self.screen is not dashboard:
                    self.pop_screen()

    async def validate_split_checkout(self, dashboard: Dashboard, row: CheckoutRow | None) -> CheckoutRow | None:
        if row is None or (row.branch is None and row.worktree is None):
            return None
        await self.refresh_changed_checkout(row)
        return next((current for current in dashboard.checkout_rows() if current.key == row.key), None)

    async def restore_history_position(
        self, dashboard: Dashboard, screen: CommitList | CommitReview | CommitFiles | PatchView,
    ) -> bool:
        chain = self.screen_stack
        source = next((item for item in reversed(chain) if isinstance(item, (CommitList, RecentCommits))), None)
        key = None
        if isinstance(source, CommitList):
            ref, commits, in_main = source.ref, source.commits, source.in_main
            key = source.checkout_key
        elif isinstance(source, RecentCommits):
            ref, commits, in_main = source.branch.ref, source.ordered_commits(), source.in_main
        else:
            checkout = dashboard.selected_checkout
            ref = checkout.commit_ref if checkout else None
            key = checkout.key if checkout else None
            commits, in_main = dashboard.commits, dashboard.in_main
        def matching_row() -> CheckoutRow | None:
            rows = [
                row for row in dashboard.checkout_rows()
                if row.head and (row.commit_ref == ref or (row.branch and row.branch.name == ref))
            ]
            if key is not None:
                exact = next((row for row in rows if row.key == key), None)
                if exact is not None:
                    return exact
                # Detached worktrees can have identical heads.
                rows = [row for row in rows if row.branch is not None]
            return rows[0] if rows else None

        if row := matching_row():
            await self.refresh_changed_checkout(row)
        elif ref:
            await self.refresh_repo(self.view.repo)
        row = matching_row()
        if row is None:
            screen.reason(f"No checkout in the split view matches {ref or 'this commit history'}.")
            return False

        path = None
        if isinstance(screen, CommitList):
            level, sha = 2, screen.saved.selection
        elif isinstance(screen, CommitFiles):
            details = screen.review.details
            assert details is not None
            level, sha = 4, details.commit.sha
            changed = {file.path for file in details.files}
            if screen.chosen and not screen.chosen.directory and screen.chosen.path in changed:
                path = screen.chosen.path
            elif changed:
                path = min(changed)
        else:
            level, sha = 3, screen.details.commit.sha
            if isinstance(screen, PatchView) and screen.file_path is not None:
                level, path = 5, screen.file_path
                dashboard.set_syntax(screen.syntax)
        if self.screen is screen:
            await dashboard.restore_drill(row, level, sha=sha, path=path, commits=commits, in_main=in_main)
            return True
        return False

    async def show_checkout_commits(self, row: CheckoutRow) -> None:
        screen = self.screen
        ref = row.commit_ref
        if row.head is None or ref is None:
            if isinstance(screen, GaitScreen):
                screen.reason("This row has no Git commits.")
            return
        await self.show_commits(ref, checkout_key=row.key)

    async def show_commits(self, ref: str, *, checkout_key: str | None = None) -> None:
        screen = self.screen
        try:
            commits = await self.view.repo.log(ref)
            in_main = await self.commits_in_main(commits)
        except (CommandError, OSError) as error:
            if isinstance(screen, GaitScreen):
                screen.reason(str(error))
        else:
            if self.screen is screen:
                self.push_history(CommitList(ref, commits, in_main=in_main, checkout_key=checkout_key))

    async def show_commit_details(self, commit: Commit) -> None:
        screen = self.screen
        try:
            details = await commit_details(self.view.repo, commit)
        except (CommandError, OSError) as error:
            if isinstance(screen, GaitScreen):
                screen.reason(str(error))
        else:
            if self.screen is screen:
                self.push_history(CommitReview(details))

    async def show_patch(self, details: CommitDetails, path: Path | None = None) -> None:
        screen = self.screen
        try:
            patch = await commit_patch(self.view.repo, details.commit.sha, path)
        except (CommandError, OSError) as error:
            if isinstance(screen, GaitScreen):
                screen.reason(str(error))
        else:
            if self.screen is screen:
                self.push_history(PatchView(details, patch, path))

    async def dashboard_action(self, name: str, row: CheckoutRow | None, *, screen: GaitScreen) -> None:
        if name == "log":
            chosen = row.branch if row else None
            if chosen is None:
                chosen = next((candidate for candidate in await self.view.repo.branches() if candidate.name == self.view.main_branch), None)
            if chosen is None:
                screen.reason("There are no commits to show.")
                return
            await self.show_recent(chosen)
        elif name == "cherry-pick" and row and row.branch:
            branch = row.branch
            commits = await self.view.repo.log(branch.sha, limit=1)
            if commits:
                await self.choose_cherry(screen, branch, tuple(commits), cross_repo=False)
        elif name == "rebase" or name == "merge":
            await self.show_setup(name, row, screen)
        elif name == "fast-forward" and row and row.branch and row.branch.remote:
            await self.show_remote_fast_forward(screen, row.branch)
        elif name == "base":
            await self.show_base(screen)
        elif name == "fetch":
            self.push_screen(FetchScreen())
        elif name == "remotes":
            self.push_screen(Remotes())
        elif name == "pull":
            self.show_pull(screen)
        elif name == "cleanup" and row and row.branch and not row.branch.remote:
            await self.show_cleanup(screen, row.branch.name)
        elif name == "resume" and self.active_operation is not None:
            state = self.active_operation
            if state.phase == "conflict":
                await self.open_conflict(state)
            else:
                await self.show_progress(state)
        elif name == "resume" and self.view.adopted is not None:
            try:
                state = await adopt_operation(self.view.repo, self.view.adopted[0])
                self.operation = state
                await self.open_conflict(state)
            except (OSError, RuntimeError, ValueError) as error:
                screen.reason(str(error))
        elif name == "abort" and (self.active_operation is not None or self.view.adopted is not None):
            self.confirm_abort(self.abort_confirmed)
        elif name in {"resume", "abort"} and self.view.adopted is None:
            screen.reason("There is no Git operation in progress.")
        else:
            screen.reason("This action is unavailable.")

    @property
    def main_branch(self) -> Branch | None:
        ref = f"refs/heads/{self.view.main_branch}"
        return next((row.branch for row in self.view.rows if row.branch and row.branch.ref == ref), None)

    async def commits_in_main(self, commits: list[Commit], *, tip: str | None = None) -> set[str]:
        main = self.main_branch
        if main is None:
            return set()
        if tip == main.sha:
            return {commit.sha for commit in commits}
        return await self.view.repo.commits_reachable_from(commits, main.sha)

    async def show_remote_fast_forward(self, screen: GaitScreen, remote: Branch) -> None:
        if self.active_operation or self.view.adopted:
            screen.reason("Finish or abort the current operation first.")
            return
        if (main := self.main_branch) is None:
            screen.reason("The main branch must have a commit before you start.")
            return
        try:
            preview = await compare_upstream(self.view.repo, main, remote)
        except (OSError, RuntimeError, ValueError) as error:
            screen.reason(str(error))
            return
        if not preview.incoming:
            screen.reason(f"{main.name} already contains {remote.name}.")
        elif preview.divergence:
            screen.reason(preview.divergence)
        else:
            self.push_screen(
                ConfirmDialog(
                    "Fast-forward the main branch?",
                    f"Advance {main.name} from {main.sha[:8]} to {remote.name} at {remote.sha[:8]}.",
                    "Fast-forward",
                ),
                lambda accepted: self.remote_fast_forward_confirmed(screen, preview, accepted),
            )

    def show_checkout_changes(
        self, screen: GaitScreen, error: DirtyCheckout, *, autostash: Callable[[Path], Awaitable[None]] | None = None,
    ) -> None:
        if self.screen is screen:
            if error.description != FAST_FORWARD_DESTINATION:
                autostash = None
            self.push_screen(CheckoutChanges(error.repo, error.description, autostash=autostash))

    async def remote_fast_forward_confirmed(self, screen: GaitScreen, preview: PullPreview, accepted: bool | None) -> None:
        if not accepted:
            return
        repo = self.view.repo
        try:
            message = await fast_forward_pull(repo, preview)
            await self.refresh_repo(repo)
            self.show_operation_result(None, message)
        except DirtyCheckout as error:
            self.show_checkout_changes(screen, error)
        except (OSError, RuntimeError, ValueError) as error:
            screen.reason(str(error))

    async def show_main_upstream(self, screen: GaitScreen, row: CheckoutRow) -> None:
        if self.active_operation or self.view.adopted:
            screen.reason("Finish or abort the current operation first.")
            return
        main = self.main_branch
        if main is None or row.branch is None:
            return
        try:
            preview = await compare_upstream(self.view.repo, main, row.branch)
        except (OSError, RuntimeError, ValueError) as error:
            screen.reason(str(error))
        else:
            self.push_screen(PullScreen(preview, reconcile=True))

    def show_pull(self, screen: GaitScreen, reports: tuple[FetchReport, ...] = ()) -> None:
        if self.active_operation or self.view.adopted:
            screen.reason("Finish or abort the current operation first.")
            return
        screen.run_worker(self.open_pull(screen, reports), group="prepare-pull", exclusive=True)

    async def open_pull(self, screen: GaitScreen, reports: tuple[FetchReport, ...]) -> None:
        try:
            preview = await prepare_pull(self.view.repo, fetch=True, reports=reports)
            await self.refresh_repo(self.view.repo)
        except DirtyCheckout as error:
            self.show_checkout_changes(screen, error)
            return
        except (OSError, RuntimeError, ValueError) as error:
            screen.reason(str(error))
        else:
            if self.screen is screen:
                self.push_screen(PullScreen(preview))

    async def run_pull(self, screen: PullScreen, preview: PullPreview, strategy: PullStrategy) -> None:
        repo = self.view.repo
        try:
            if strategy == "force-push":
                self.push_screen(
                    ConfirmDialog(
                        "Overwrite the upstream branch?",
                        f"Replace {preview.upstream.name} with {preview.local.name} and remove "
                        f"{len(preview.incoming)} incoming commit(s) from the remote branch.",
                        "Force push", destructive=True,
                    ),
                    lambda accepted: self.overwrite_main_upstream(screen, preview, accepted),
                )
                return
            can_fast_forward = not (preview.outgoing and preview.incoming)
            prefer_fast_forward = strategy == "rebase" or (strategy == "merge" and not screen.reconcile)
            if strategy == "ff-only" or (prefer_fast_forward and can_fast_forward):
                message = await fast_forward_pull(repo, preview)
                await self.refresh_repo(repo)
                self.show_operation_result(None, message)
            else:
                plan = await pull_operation(repo, preview, strategy)
                await self.start_operation(screen, plan, {})
        except DirtyCheckout as error:
            self.show_checkout_changes(screen, error)
        except (OSError, RuntimeError, ValueError) as error:
            screen.reason(str(error))

    async def overwrite_main_upstream(self, screen: PullScreen, preview: PullPreview, accepted: bool | None) -> None:
        if not accepted:
            return
        repo = self.view.repo
        try:
            message = await overwrite_upstream(repo, preview)
            await self.refresh_repo(repo)
            self.show_operation_result(None, message)
        except (OSError, RuntimeError, ValueError) as error:
            screen.reason(str(error))

    async def show_recent(self, branch: Branch, *, replace: bool = False) -> None:
        repo = self.view.repo
        branch = Branch(branch.ref, await repo.resolve(branch.ref), branch.upstream)
        commits = await repo.read_log("-120", "--first-parent", branch.sha)
        in_main = await self.commits_in_main(commits, tip=branch.sha)
        screen = RecentCommits(branch, commits, in_main)
        if replace:
            self.switch_screen(screen)  # pyright: ignore[reportUnknownMemberType]
        else:
            self.push_screen(screen)

    async def rename_selected(self, screen: GaitScreen, branch: Branch, commits: tuple[Commit, ...]) -> None:
        repo = self.view.repo
        shas = tuple(commit.sha for commit in commits)
        try:
            originals, pushed = await asyncio.gather(initial_messages(repo, shas), pushed_commits(repo, shas))
            await self.edit_rename(screen, branch, originals, originals, pushed)
        except (RuntimeError, OSError, ValueError) as error:
            screen.reason(str(error))

    async def edit_rename(
        self, screen: GaitScreen, branch: Branch, originals: dict[str, str],
        current: dict[str, str], pushed: dict[str, tuple[str, ...]],
    ) -> None:
        repo = self.view.repo
        scratch = Scratch.create("commit-rename.txt", (StateStore(repo).editor_directory,))
        try:
            atomic_write(scratch.path, render_rename(branch.name, current))
        except BaseException:
            scratch.close()
            raise

        async def accept() -> None:
            edited = parse_rename(scratch.path.read_text(encoding="utf-8"), set(originals))
            scratch.close()

            def review() -> None:
                if isinstance(screen, RenameReview):
                    screen.updated = edited
                    screen.query_one("#rename-preview", Static).update(screen.summary())
                else:
                    self.push_screen(RenameReview(branch, originals, edited, pushed))

            self.call_after_refresh(review)

        await editing.edit(screen, repo, EditJob(repo.root, scratch.path, "Editing selected commit messages", accept, scratch.close, scratch, message=True))

    async def choose_cherry(
        self, screen: GaitScreen, source: Branch, commits: tuple[Commit, ...], *, cross_repo: bool,
    ) -> None:
        if self.active_operation or self.view.adopted:
            screen.reason("Finish or abort the current operation first.")
            return
        repo = self.view.repo
        branches = await repo.branches()
        remotes = await repo.remotes() if cross_repo else []
        dialog = CherryDialog(repo, source, commits, branches, remotes, self.view.main_branch, cross_repo=cross_repo)

        async def apply(request: CherryRequest | None) -> None:
            if request is None:
                return
            if not request.cross_repo:
                plan = OperationPlan("cherry-pick", source, request.branch, request.commits, request.mode)
                await self.start_operation(screen, plan, {})
                return
            try:
                state = await start_transfer(
                    repo, request.repository, source.name, request.branch, request.commits, request.mode,
                    ask_to_push=request.ask_to_push,
                )
                if request.repository.common_dir != repo.common_dir:
                    self.transfer_origin = repo
                    await self.refresh_repo(request.repository)
                    self.store = StateStore(request.repository)
                self.operation = state
                self.push_screen(Progress(state, request.commits))
            except (RuntimeError, OSError, ValueError, CalledProcessError) as error:
                screen.reason(str(error))

        self.push_screen(dialog, apply)

    async def show_setup(self, kind: SetupKind, row: CheckoutRow | None, screen: GaitScreen) -> None:
        if self.active_operation is not None or self.view.adopted is not None:
            screen.reason("Finish or abort the current operation first.")
            return
        available = await self.view.repo.branches()
        destination = next((branch for branch in available if not branch.remote and branch.name == self.view.main_branch), None)
        if destination is None:
            screen.reason("The main branch must have a commit before you start.")
            return
        chosen = row.branch if row and row.branch and row.branch.ref != destination.ref else None
        if chosen is None or (chosen.remote and kind == "rebase"):
            chosen = next(
                (item.branch for item in self.view.rows if item.branch and not item.branch.remote and item.branch.ref != destination.ref),
                None,
            )
        if chosen is None:
            screen.reason("There is no other branch to replay.")
            return
        self.push_screen(OperationSetup(kind, chosen, destination))

    async def show_base(self, screen: GaitScreen) -> None:
        if self.active_operation or self.view.adopted:
            screen.reason("Finish or abort the current operation first.")
            return
        try:
            history = await inspect_base(self.view.repo)
        except (OSError, RuntimeError, ValueError) as error:
            screen.reason(str(error))
            return

        def setup(direction: BaseDirection | None) -> None:
            if direction:
                source, destination = (history.shared, history.local) if direction == "merge" else (history.local, history.shared)
                self.push_screen(OperationSetup(direction, source, destination, fast_forward_destination=False, fixed_branches=True))

        self.push_screen(BaseDirectionDialog(history), setup)

    async def start_operation(
        self, screen: GaitScreen, plan: OperationPlan, edits: dict[str, CommitEdit], *, autostash: Path | None = None,
    ) -> None:
        try:
            state = await Sequencer(self.view.repo).start(plan, edits, autostash=autostash)
        except DirtyCheckout as error:
            async def start_with_autostash(path: Path) -> None:
                await self.start_operation(screen, plan, edits, autostash=path)

            self.show_checkout_changes(
                screen, error, autostash=start_with_autostash if plan.kind == "rebase" and plan.fast_forward_destination else None,
            )
            return
        except (RuntimeError, OSError, CalledProcessError) as error:
            screen.reason(str(error))
            return
        self.operation = state
        self.push_screen(Progress(state, plan.commits))

    async def preview_message(self, screen: OperationPreview, selection: str) -> None:
        await editing.preview_message(screen, selection)

    async def show_progress(self, state: OperationState, *, replace: bool = False) -> None:
        repo = await transfer_source(self.view.repo, state)
        slots = asyncio.Semaphore(8)

        async def read_commit(sha: str) -> Commit:
            async with slots:
                return (await repo.log(sha, 1))[0]

        commits = await asyncio.gather(*(read_commit(sha) for sha in state.commits))
        screen = Progress(state, tuple(commits))
        if replace:
            self.switch_screen(screen)  # pyright: ignore[reportUnknownMemberType]
        else:
            self.push_screen(screen)

    async def open_conflict(
        self, state: OperationState, *, replace: bool = False, expected: GaitScreen | None = None,
    ) -> bool:
        try:
            checkout = await operation_checkout(self.view.repo, state.worktree)
            session = ConflictSession(checkout, state)
            review, files = await asyncio.gather(review_conflict(session), session.files())
        except (OSError, RuntimeError, ValueError) as error:
            if expected is None or self.screen is expected:
                self.show_operation_result(state, str(error), failed=True)
            return False
        if expected is not None and self.screen is not expected:
            return False
        screen = ConflictOverview(session, review, files)
        if replace:
            self.switch_screen(screen)  # pyright: ignore[reportUnknownMemberType]
        else:
            self.push_screen(screen)
        return True

    async def view_original(self, review: Review, session: ConflictSession | None, path: Path | None = None) -> None:
        if path is None and not review.files:
            if isinstance(self.screen, GaitScreen):
                self.screen.reason("This commit has no changed files.")
            return
        if path is None:
            path = review.files[0].path
        patch = await review.patch(path)
        self.push_screen(OriginalDiff(review, session, path, patch))

    async def continue_conflict(self, screen: ConflictOverview) -> None:
        await self.run_continue_check(screen)

    async def finish_resolving(self, accepted: bool | None) -> None:
        if accepted:
            while len(self.screen_stack) > 2 and not isinstance(self.screen, ConflictOverview):
                await self.pop_screen()

    async def whole_file(self, screen: GaitScreen, session: ConflictSession, path: Path) -> None:
        file = await session.file(path)

        async def apply(choice: Choice | None) -> None:
            if choice is None:
                return
            if choice == "edited":
                await self.edit_repository_file(screen, session.repo, path, session)
                return

            async def confirm(accepted: bool | None) -> None:
                if not accepted:
                    return
                try:
                    await session.take_file(path, choice, overwrite=file.externally_edited)
                except (OSError, RuntimeError, ValueError) as error:
                    screen.reason(str(error))
                    return
                if isinstance(screen, HunkView):
                    await screen.reload_file()
                elif isinstance(screen, FileBrowser):
                    await screen.refresh_files()

            if file.externally_edited or any(pick.choice == "edited" for pick in file.record.current.choices.values()):
                self.push_screen(
                    ConfirmDialog("Replace manual edits?", f"Taking this side will replace the edited contents of {path}.", "Replace", destructive=True),
                    confirm,
                )
            else:
                await confirm(True)

        self.push_screen(WholeFilePicker(session.roles, file), apply)

    async def edit_conflict_message(self, screen: ConflictOverview) -> None:
        await editing.conflict_message(screen)

    async def edit_conflict_hunk(self, screen: HunkView) -> None:
        await editing.edit_hunk(screen)

    async def edit_repository_file(
        self, screen: GaitScreen, repo: Repository, path: Path, session: ConflictSession | None,
    ) -> None:
        await editing.edit_file(screen, repo, path, session)

    def show_operation_result(
        self, state: OperationState | None, message: str, *, failed: bool = False, aborted: bool = False,
    ) -> None:
        result = OperationResult(state, message, failed=failed, aborted=aborted)
        if isinstance(self.screen, Progress):
            self.switch_screen(result)  # pyright: ignore[reportUnknownMemberType]
        else:
            self.push_screen(result)
        if state and state.push_remote and (state.kind == "rebase" or state.ask_to_push) and not (failed or aborted):
            self.call_after_refresh(self.confirm_push, state)

    def confirm_abort(self, callback: Callable[[bool | None], Awaitable[None]]) -> None:
        state = self.active_operation
        if state is not None and not state.adopted:
            kind = state.kind
            branch = state.branch if kind == "rebase" else state.destination
            tag = shorten_branch(state.backup, 17)
            message = f"{branch} will be restored from {tag}.\nManual resolutions so far will be lost."
        elif state is not None:
            kind = state.kind
            message = "Git will restore the checkout to its pre-operation state. Manual resolutions so far will be lost."
        elif adopted := self.view.adopted:
            kind = adopted[1].kind
            message = "Git will restore the checkout to its pre-operation state. Manual resolutions so far will be lost."
        else:
            return
        self.push_screen(ConfirmDialog(f"Abort {kind}?", message, "Abort", destructive=True), callback)

    async def abort_confirmed(self, accepted: bool | None) -> None:
        if accepted:
            await self.run_abort()

    async def run_abort(self) -> None:
        repo = self.view.repo
        try:
            report = await abort_operation(repo)
        except (OSError, RuntimeError) as error:
            self.show_operation_result(self.operation, str(error), failed=True)
            return
        self.operation = None
        await self.refresh_repo(repo)
        self.show_operation_result(None, report.message, aborted=True)

    async def menu(self, repo: Repository | None = None) -> None:
        origin = self.transfer_origin
        self.transfer_origin = None
        await self.refresh_repo(repo or origin or self.view.repo)
        self.store = StateStore(self.view.repo)
        self.operation = self.store.load_operation()
        while len(self.screen_stack) > 2 and not isinstance(self.screen, Remotes):
            await self.pop_screen()

    def leave_for_continue(self) -> None:
        if not self.handoff_pending:
            self.handoff_pending = True
            self.run_worker(self.write_handoff(), group="handoff", exclusive=True)

    async def write_handoff(self) -> None:
        try:
            state, paths = await prepare_handoff(self.view.repo)
            self.operation = state
            target = self.view.repo.root if self.transfer_origin else None
            store = StateStore(self.view.repo)
            notice = save_handoff(state, paths, store, self.view.repo.root)
            self.exit_output = handoff(state, paths, store, self.view.repo.root, target=target)
            self.exit_output.append("\n\n").append_text(notice)
            self.exit_message = self.exit_output.plain
            self.persist_ui()
            self.exit()
        except (OSError, RuntimeError, ValueError) as error:
            if isinstance(self.screen, GaitScreen):
                self.screen.reason(str(error))
        finally:
            self.handoff_pending = False

    async def result_cleanup(self, screen: GaitScreen, state: OperationState) -> None:
        await self.show_cleanup(screen, state.branch)

    async def show_cleanup(self, screen: GaitScreen, branch: str) -> None:
        try:
            root = await Repository.open(self.view.primary)
            cleanup = await prepare_cleanup(root, branch, self.view.paseo, self.view.overview)
        except (OSError, RuntimeError, ValueError) as error:
            screen.reason(str(error))
            return
        self.push_screen(CleanupScreen(cleanup))

    def confirm_push(self, state: OperationState) -> None:
        if state.kind == "rebase" and state.push_remote:
            self.push_screen(
                ConfirmDialog(
                    "Force push the rebased upstream?",
                    f"Replace {state.branch} at {state.source_head[:8]} with the rebased tip {state.result_head[:8]}.",
                    "Force push", destructive=True,
                ),
                lambda accepted: self.push_reverse_rebase(state, accepted),
            )
            return
        if state.kind == "patch" and state.push_remote:
            self.push_screen(
                ConfirmDialog("Push patched branch?", f"Push to {state.destination}?", "Push"),
                lambda accepted: self.push_patch_confirmed(state, accepted),
            )
            return
        ref = state.destination_ref if state.kind != "rebase" or state.fast_forward_destination else state.source_ref
        name = ref.removeprefix("refs/heads/")
        self.push_screen(
            ConfirmDialog("Push branch?", f"Push {name} to its configured upstream?", "Push"),
            lambda accepted: self.push_confirmed(ref, accepted),
        )

    async def push_reverse_rebase(self, state: OperationState, accepted: bool | None) -> None:
        if not accepted or not isinstance(self.screen, GaitScreen):
            return
        repo = self.view.repo
        try:
            await push_with_lease(repo, state.push_remote, state.push_ref, state.source_head, state.result_head)
            await self.refresh_repo(repo)
            self.notify(f"Pushed {state.branch}.")
        except (OSError, RuntimeError) as error:
            self.screen.reason(str(error))

    async def push_patch_confirmed(self, state: OperationState, accepted: bool | None) -> None:
        if not accepted or not isinstance(self.screen, GaitScreen):
            return
        try:
            await push_transfer(self.view.repo, state)
            self.notify(f"Pushed {state.destination}.")
        except (OSError, RuntimeError) as error:
            self.screen.reason(str(error))

    async def push_confirmed(self, ref: str, accepted: bool | None) -> None:
        if not accepted or not isinstance(self.screen, GaitScreen):
            return
        try:
            branch = next((branch for branch in await self.view.repo.branches() if branch.ref == ref), None)
            if branch is None or branch.upstream is None:
                raise OperationError("Set an upstream before pushing this branch.")
            name = branch.name
            remotes = await self.view.repo.remotes()
            tracking = branch.upstream.removeprefix("refs/remotes/")
            remote = next((item.name for item in remotes if tracking.startswith(f"{item.name}/")), None)
            if remote is None:
                raise OperationError("The upstream does not refer to a configured remote.")
            upstream = tracking.removeprefix(f"{remote}/")
            await self.view.repo.git.run("push", "--", remote, f"{ref}:refs/heads/{upstream}")
        except (OSError, RuntimeError) as error:
            self.screen.reason(str(error))
        else:
            self.notify(f"Pushed {name}.")

    def action_help(self) -> None:
        operation = self.active_operation
        if operation:
            self.push_screen(HelpDialog(operation.destination, operation.branch))
        else:
            self.push_screen(HelpDialog())

    async def action_interrupt(self) -> None:
        if isinstance(self.screen, EditorWatch):
            self.screen.interrupt()
            return
        await self.action_quit()

    async def action_quit(self) -> None:
        if isinstance(self.screen, EditorWatch):
            self.screen.action_discard_changes()
            return
        self.persist_ui()
        if self.active_operation or (self.repository_view and self.view.adopted):
            self.push_screen(
                ConfirmDialog("Quit Gait?", "The operation is still in progress. Run gait continue to resume.", "Quit"),
                self.confirm_quit,
            )
            return
        self.exit()

    def confirm_quit(self, accepted: bool | None) -> None:
        if accepted:
            self.exit()

    async def on_event(self, event: Event) -> None:
        if isinstance(event, Key) and not event.is_forwarded and self.screen_stack and isinstance(self.screen, GaitScreen):
            self.screen.clear_reason()
        await super().on_event(event)
