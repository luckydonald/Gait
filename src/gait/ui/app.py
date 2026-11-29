"""Gait's Textual application and screen routing."""

from pathlib import Path
from shutil import which
from typing import ClassVar

from pydantic import ValidationError
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.events import Event, Key
from textual.widgets import Static

from gait.core.git.details import CommitDetails, commit_patch
from gait.core.git.repo import Commit, Repository
from gait.core.git.runner import CommandError
from gait.core.state import OperationState, StateStore, UiState
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.dialogs.help import HelpDialog
from gait.ui.screens.base import HELP, QUIT, GaitScreen
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.history import CommitList, PatchView
from gait.ui.screens.repository_view import CheckoutRow, RepositoryView, load_repository_view
from gait.ui.widgets.chrome import KeyFooter, TitleBar, TitleContext


class GaitApp(App[None]):
    CSS_PATH = "gait.tcss"
    TITLE = "Gait"
    BINDINGS: ClassVar[list[BindingType]] = [
        HELP, QUIT, Binding("ctrl+c", "quit", show=False, priority=True),
    ]

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.checkout = path.resolve()
        self.repository_view: RepositoryView | None = None
        self.store: StateStore | None = None
        self.recent: list[Commit] = []
        self.operation: OperationState | None = None
        self.ui_state = UiState()

    @property
    def view(self) -> RepositoryView:
        assert self.repository_view is not None
        return self.repository_view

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
        counts = ""
        if status.counts and status.upstream:
            counts = f"↑{status.counts.ahead} ↓{status.counts.behind} {status.upstream.split('/')[0]}"
        space = view.overview.workspace_at(root) if view.overview else None
        paseo = f"paseo {space.title} ✓" if space else ("paseo ✓" if view.paseo else "")
        operation = self.operation
        mode = ""
        if operation:
            progress = f" {min(operation.index + 1, len(operation.commits))}/{len(operation.commits)}" if operation.commits else ""
            mode = f"{operation.kind.upper()}{progress} {operation.branch} → {operation.destination}"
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
        screen = Dashboard()
        await self.push_screen(screen)
        if startup_warning:
            screen.reason(startup_warning)

    async def refresh_repo(self, repo: Repository) -> None:
        view = await load_repository_view(repo)
        self.repository_view = view
        main = next((row.branch for row in view.rows if row.name == view.main_branch and row.branch and not row.branch.remote), None)
        self.recent = await repo.log(main.sha if main else "HEAD")

    def persist_ui(self) -> None:
        if self.store:
            self.store.save_ui(self.ui_state)

    async def show_commits(self, ref: str, selected: str | None = None) -> None:
        commits = await self.view.repo.log(ref)
        self.push_screen(CommitList(ref, commits, selected))

    async def show_checkout_commits(self, row: CheckoutRow) -> None:
        if row.head is None:
            if isinstance(self.screen, GaitScreen):
                self.screen.reason("This row has no Git commits.")
            return
        await self.show_commits(row.branch.ref if row.branch else row.head)

    async def show_patch(self, details: CommitDetails, path: Path | None = None) -> None:
        patch = await commit_patch(self.view.repo, details.commit.sha, path)
        self.push_screen(PatchView(details, patch, path))

    async def dashboard_action(self, name: str, row: CheckoutRow | None, *, screen: GaitScreen) -> None:
        if name == "log":
            await self.show_commits(self.view.main_branch)
            return
        if name in {"resume", "abort"} and self.operation is None and self.view.adopted is None:
            screen.reason("There is no Git operation in progress.")
            return
        screen.reason("This action is unavailable.")

    def action_help(self) -> None:
        operation = self.operation
        if operation:
            self.push_screen(HelpDialog(operation.destination, operation.branch))
        else:
            self.push_screen(HelpDialog())

    async def action_quit(self) -> None:
        self.persist_ui()
        if self.operation or (self.repository_view and self.view.adopted):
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
