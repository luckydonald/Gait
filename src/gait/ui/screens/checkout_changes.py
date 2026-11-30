"""Inspect and manage changes in the checkout that blocked a Git operation."""

from collections import defaultdict
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import ClassVar, Literal

from rich.syntax import Syntax
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from gait.core.git.inprogress import detect_operation
from gait.core.git.repo import Repository, StatusEntry
from gait.core.git.runner import CommandError
from gait.core.memory_markers import check_message
from gait.core.operation import OperationError
from gait.core.settings_sync import SettingsChoice, SettingsReport, sync_settings
from gait.core.shorten import shortest_path
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.dialogs.settings_sync import SettingsSyncDialog
from gait.ui.screens.base import BACK, GaitScreen, ListScreen
from gait.ui.screens.browser import TreeEntry, build_tree_rows
from gait.ui.theme import MAIN, PASEO
from gait.ui.widgets.chrome import BindingLabels, KeyFooter
from gait.ui.widgets.select_list import Row, SelectList

type FileAction = Literal["restore", "unstage", "untrack", "stage"]


class CheckoutChanges(BindingLabels, ListScreen):
    screen_id = "checkout-changes"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "open", "open", key_display="⏎"),
        Binding("backspace", "parent", "parent dir", key_display="⌫"),
        Binding("r", "file_action('restore')", "restore…"),
        Binding("u", "file_action('unstage')", "unstage"),
        Binding("U", "file_action('untrack')", "stop tracking…", key_display="U"),
        Binding("s", "file_action('stage')", "stage"),
        Binding("a", "autostash", "autostash"),
        Binding("c", "commit", "commit staged…"),
        Binding("escape", "leave", "back", key_display="esc"),
    ]

    def __init__(
        self, repo: Repository, description: str, *, autostash: Callable[[Path], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__()
        self.repo = repo
        self.description = description
        self.autostash = autostash
        self.directory = Path()
        self.head: str | None = None
        self.branch: str | None = None
        self.entries: dict[Path, list[StatusEntry]] = {}
        self.paths: dict[str, TreeEntry] = {}
        self.staged = 0

    @property
    def chosen(self) -> TreeEntry | None:
        return self.paths.get(self.saved.selection or "")

    def contents(self) -> ComposeResult:
        yield Static(f" {self.description} has uncommitted changes\n {shortest_path(self.repo.root)}", markup=False)
        yield Static(id="checkout-changes-location", markup=False)
        yield SelectList(self.saved, id="checkout-changes-files")

    async def on_mount(self) -> None:
        try:
            status = await self.repo.status()
            self.head, self.branch = status.head, status.branch
            await self.refresh_files()
        except (OSError, RuntimeError) as error:
            self.reason(str(error))

    async def refresh_files(self) -> None:
        entries: defaultdict[Path, list[StatusEntry]] = defaultdict(list)
        for entry in (await self.repo.status(all_untracked=True)).entries:
            entries[entry.path].append(entry)
        self.entries = dict(entries)
        self.staged = sum(any(is_staged(entry) for entry in items) for items in self.entries.values())
        while self.directory != Path() and not any(path.is_relative_to(self.directory) for path in self.entries):
            self.directory = self.directory.parent
        self.paths = {
            f"dir:{entry.path}" if entry.directory else f"file:{entry.path}": entry
            for entry in build_tree_rows(self.entries, self.directory)
        }
        rows = [Row(key, self.file_label(entry)) for key, entry in self.paths.items()]
        self.query_one("#checkout-changes-location", Static).update(
            f" {self.directory.as_posix()}/   {self.staged} staged   ·   status columns: index / worktree"
        )
        self.listing.set_rows(rows or [Row("empty", Text("Checkout is clean. Go back and retry.", style=PASEO), False)])
        self.refresh_bindings()

    def file_label(self, tree: TreeEntry) -> Text:
        if tree.directory:
            return Text(f"    {tree.label}", style=MAIN)
        entries = self.entries[tree.path]
        status = " ".join(f"{entry.index}{entry.worktree}" for entry in entries)
        original = next((entry.original for entry in entries if entry.original), None)
        return Text(f"{status:<4}{tree.label}" + (f"  (from {original})" if original else ""))

    def file_actions(self) -> set[FileAction]:
        chosen = self.chosen
        if chosen is None or chosen.directory:
            return set()
        entries = self.entries[chosen.path]
        if any(entry.unmerged for entry in entries):
            return set()
        actions: set[FileAction] = set()
        if any(entry.worktree != "." for entry in entries):
            actions.add("stage")
        if any(entry.worktree not in {".", "?", "R"} and entry.index != "D" for entry in entries):
            actions.add("restore")
        if any(is_staged(entry) for entry in entries):
            actions.add("unstage")
        if any(entry.index not in {"D", "?"} for entry in entries):
            actions.add("untrack")
        return actions

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "file_action":
            return parameters[0] in self.file_actions()
        if action == "commit":
            return bool(self.staged)
        if action == "autostash":
            return self.autostash is not None and bool(self.entries)
        if action == "parent":
            return self.directory != Path()
        return True

    def binding_label(self, action: str, default: str) -> str:
        if action == "open" and self.chosen and not self.chosen.directory:
            return "diff"
        return default

    async def action_open(self) -> None:
        entry = self.chosen
        if entry is None:
            return
        try:
            if entry.directory:
                await self.open_directory(entry.path)
            else:
                await self.show_diff(entry)
        except (OSError, RuntimeError) as error:
            self.reason(str(error))

    async def show_diff(self, entry: TreeEntry) -> None:
        entries = self.entries[entry.path]
        paths = change_paths(entry.path, entries)
        staged = await file_diff(self.repo, paths, staged=True)
        unstaged = await file_diff(self.repo, paths)
        if any(item.index == "?" for item in entries):
            result = await self.repo.git.run(
                "diff", "--no-index", "--no-ext-diff", "--no-textconv", "--", "/dev/null", entry.path.as_posix(), check=False,
            )
            if result.returncode not in {0, 1}:
                raise CommandError(result)
            unstaged += result.text
        self.gait.push_screen(CheckoutDiff(entry.path, staged, unstaged))

    async def action_parent(self) -> None:
        try:
            await self.open_directory(self.directory.parent)
        except (OSError, RuntimeError) as error:
            self.reason(str(error))

    async def open_directory(self, path: Path) -> None:
        self.directory = path
        await self.refresh_files()

    async def verify_checkout(self) -> None:
        status = await self.repo.status()
        if (status.head, status.branch) != (self.head, self.branch):
            raise OperationError("The checkout changed. Go back and reopen the changes viewer.")
        if status.unmerged or await detect_operation(self.repo) is not None:
            raise OperationError("Finish the Git operation in this checkout before editing its changes.")

    async def action_file_action(self, action: FileAction) -> None:
        entry = self.chosen
        if entry is None or action not in self.file_actions():
            return
        entries = self.entries[entry.path]
        paths = (entry.path.as_posix(),)
        if action == "unstage" and any(item.index == "R" for item in entries):
            paths = change_paths(entry.path, entries)
        if action == "stage" and any(item.worktree == "R" for item in entries):
            paths = change_paths(entry.path, entries)
        if action in {"restore", "untrack"}:
            try:
                expected = await file_diff(self.repo, paths, staged=action == "untrack", binary=True)
            except (OSError, RuntimeError) as error:
                self.reason(str(error))
                return
            if action == "restore":
                message = f"Discard unstaged changes to {entry.path} and restore it from the index?"
                label = "Restore"
            else:
                message = f"Remove {entry.path} from the index? Git will keep the file on disk and stage its removal."
                label = "Stop tracking"

            async def confirmed(accepted: bool | None) -> None:
                if accepted:
                    await self.apply_file_action(action, paths, expected)

            self.gait.push_screen(ConfirmDialog(f"{label} file?", message, label, destructive=action == "restore"), confirmed)
        else:
            await self.apply_file_action(action, paths)

    async def apply_file_action(self, action: FileAction, paths: tuple[str, ...], expected: str | None = None) -> None:
        args = {
            "restore": ("restore", "--worktree"),
            "unstage": ("restore", "--staged"),
            "untrack": ("rm", "--cached"),
            "stage": ("add", "-A"),
        }[action]
        try:
            await self.verify_checkout()
            if expected is not None:
                actual = await file_diff(self.repo, paths, staged=action == "untrack", binary=True)
                if actual != expected:
                    raise OperationError("The file changed while confirming. Review it and try again.")
            await self.repo.git.run("--literal-pathspecs", *args, "--", *paths)
            await self.refresh_files()
            self.clear_reason()
        except (OSError, RuntimeError) as error:
            self.reason(str(error))

    async def action_commit(self) -> None:
        try:
            if not await self.staged_snapshot():
                self.reason("There are no staged changes to commit.")
                return
        except (OSError, RuntimeError) as error:
            self.reason(str(error))
            return
        preview = await sync_settings(self.repo, apply=False)
        if preview.warning:
            self.reason(preview.warning)
        if not preview.report.files:
            await self.ask_message(preview.warning)
            return

        async def decided(choice: SettingsChoice | None) -> None:
            if choice == "skip" or (choice == "apply" and await self.apply_settings(preview.report)):
                await self.ask_message()

        self.gait.push_screen(SettingsSyncDialog(preview.report), decided)

    async def apply_settings(self, reviewed: SettingsReport) -> bool:
        try:
            await self.verify_checkout()
            current = await sync_settings(self.repo, apply=False)
            if not current.warning and current.report != reviewed:
                raise OperationError("The settings changed while reviewing the sync. Review them and try again.")
            applied = current if current.warning else await sync_settings(self.repo, apply=True)
            if applied.warning:
                raise OperationError(applied.warning)
            await self.refresh_files()
            self.clear_reason()
        except (OSError, RuntimeError) as error:
            self.reason(str(error))
            return False
        return True

    async def ask_message(self, warning: str = "") -> None:
        """Commit the changes staged right now, once the message is entered."""
        try:
            expected = await self.staged_snapshot()
        except (OSError, RuntimeError) as error:
            self.reason(str(error))
            return
        deletions = await check_message(self.repo, "")

        async def commit(message: str | None) -> None:
            if message is None:
                return
            try:
                await self.verify_checkout()
                if await self.staged_snapshot() != expected:
                    raise OperationError("Staged changes changed while entering the message. Review them and try again.")
                completed = await check_message(self.repo, message)
                if completed.result.markers != deletions.result.markers:
                    raise OperationError("The memory deletion markers changed. Review them and try again.")
                await self.repo.git.run("commit", "-m", completed.result.message)
                self.head = await self.repo.resolve("HEAD")
                await self.refresh_files()
                self.clear_reason()
            except (OSError, RuntimeError) as error:
                self.reason("\n".join(text for text in (str(error), warning, deletions.warning) if text))

        self.gait.push_screen(StagedCommitDialog(self.staged, deletions.result.markers), commit)

    async def action_autostash(self) -> None:
        if self.autostash is None or not self.entries:
            return
        try:
            await self.verify_checkout()
        except (OSError, RuntimeError) as error:
            self.reason(str(error))
            return
        super().action_back()
        await self.autostash(self.repo.root)

    async def staged_snapshot(self) -> str:
        return await self.repo.git.text("diff", "--cached", "--raw", "--no-abbrev", "-z", "--")

    async def action_leave(self) -> None:
        try:
            await self.gait.refresh_repo(self.gait.view.repo)
        except (OSError, RuntimeError) as error:
            self.notify(str(error), severity="error")
        super().action_back()


def is_staged(entry: StatusEntry) -> bool:
    return entry.index not in {".", "?"} and not entry.unmerged


def change_paths(path: Path, entries: list[StatusEntry]) -> tuple[str, ...]:
    originals = tuple(entry.original.as_posix() for entry in entries if entry.original and "R" in (entry.index, entry.worktree))
    return (path.as_posix(), *originals)


async def file_diff(
    repo: Repository, paths: tuple[str, ...], *, staged: bool = False, binary: bool = False,
) -> str:
    flags = (("--cached",) if staged else ()) + (("--binary",) if binary else ())
    return await repo.git.text("--literal-pathspecs", "diff", "--no-ext-diff", "--no-textconv", *flags, "--", *paths)


class CheckoutDiff(GaitScreen):
    screen_id = "checkout-diff"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("up", "scroll(-1)", "scroll", key_display="↑↓"),
        Binding("down", "scroll(1)", "scroll", key_display="↑↓"),
        Binding("pageup", "page(-1)", "page", key_display="PgUp/PgDn"),
        Binding("pagedown", "page(1)", "page", key_display="PgUp/PgDn"),
        BACK,
    ]

    def __init__(self, path: Path, staged: str, unstaged: str) -> None:
        super().__init__()
        self.path = path
        self.staged = staged
        self.unstaged = unstaged

    def contents(self) -> ComposeResult:
        yield Static(f" {self.path}", markup=False)
        with VerticalScroll(id="patch-scroll"):
            for label, patch in (("Staged", self.staged), ("Unstaged", self.unstaged)):
                if patch:
                    yield Static(f" {label}")
                    yield Static(Syntax(patch, "diff", theme="ansi_dark", background_color="default"))
            if not (self.staged or self.unstaged):
                yield Static(" No diff available.")

    def action_scroll(self, direction: int) -> None:
        self.query_one(VerticalScroll).scroll_relative(y=direction, animate=False, immediate=True)

    def action_page(self, direction: int) -> None:
        viewport = self.query_one(VerticalScroll)
        self.action_scroll(direction * max(1, viewport.scrollable_content_region.height - 1))


class StagedCommitDialog(ModalScreen[str]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "submit", "commit", key_display="⏎"),
        Binding("up", "scroll(-1)", "scroll markers", key_display="↑↓", priority=True),
        Binding("down", "scroll(1)", "scroll markers", key_display="↑↓", priority=True),
        Binding("escape", "cancel", "cancel", key_display="esc"),
    ]

    def __init__(self, count: int, markers: tuple[str, ...] = ()) -> None:
        super().__init__(classes="gait-modal")
        self.count = count
        self.markers = markers

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-frame", classes="destructive" if self.markers else ""):
            yield Static(f" Commit {self.count} staged file(s)")
            if self.markers:
                yield Static(" Deletes memories. Adds to the message:")
                with VerticalScroll(id="staged-markers", can_focus=False):
                    yield Static("\n".join(self.markers), markup=False)
            yield Input(placeholder="Commit message")
        yield KeyFooter()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return action != "scroll" or bool(self.markers)

    def action_scroll(self, direction: int) -> None:
        self.query_one("#staged-markers", VerticalScroll).scroll_relative(y=direction, animate=False, immediate=True)

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.action_submit()

    def action_submit(self) -> None:
        message = self.query_one(Input).value.strip()
        if message:
            self.dismiss(message)

    def action_cancel(self) -> None:
        self.dismiss()
