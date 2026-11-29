"""S08 file browser for index changes and both checkout trees."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.events import ScreenResume
from textual.widgets import Input, Static

from gait.core.conflicts.review import Review
from gait.core.conflicts.session import ConflictFile, ConflictSession
from gait.core.git.details import FileChange
from gait.core.git.repo import Repository
from gait.ui.screens.base import BACK, ListScreen
from gait.ui.screens.dashboard import column
from gait.ui.screens.source import SourceView
from gait.ui.theme import DANGER, MAIN, PASEO
from gait.ui.widgets.chrome import BindingLabels
from gait.ui.widgets.select_list import Row, SelectList

type BrowserMode = Literal["conflicts", "diff", "staged", "unstaged", "main checkout", "worktree"]


@dataclass(frozen=True, slots=True)
class TreeEntry:
    path: Path
    label: str
    directory: bool


def build_tree_rows(paths: Iterable[Path], directory: Path) -> list[TreeEntry]:
    root: dict[str, TreeEntry] = {} if directory == Path() else {"dir:../": TreeEntry(directory.parent, "..", True)}
    descendants = {path.relative_to(directory) for path in paths if path.is_relative_to(directory) and path != directory}
    by_section: dict[str, set[Path]] = {}
    for item in descendants:
        by_section.setdefault(item.parts[0], set()).add(item)
    for first, items in sorted(by_section.items()):
        if len(items) == 1:
            child = next(iter(items))
            root[child.as_posix()] = TreeEntry(directory / child, child.as_posix(), False)
            continue
        common = list(next(iter(items)).parts)
        for item in items:
            while tuple(common) != item.parts[:len(common)]:
                common.pop()
        section = Path(*common)
        root[f"dir:{first}"] = TreeEntry(directory / section, f"{section.as_posix()}/", True)
    return list(root.values())


class FileBrowser(BindingLabels, ListScreen):
    screen_id = "S08"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("tab", "mode(1)", "mode", key_display="tab"),
        Binding("shift+tab", "mode(-1)", "mode", key_display="tab"),
        Binding("enter", "open", "open", key_display="⏎"),
        Binding("A", "whole", "resolve whole file…", key_display="A"),
        Binding("E", "edit_file", "edit whole file", key_display="E"),
        Binding("backspace", "parent", "parent dir", key_display="⌫"),
        Binding("slash", "filter", "filter", key_display="/"),
        BACK,
    ]

    def __init__(self, review: Review, session: ConflictSession | None = None) -> None:
        super().__init__()
        self.review = review
        self.session = session
        self.modes: list[BrowserMode] = []
        self.mode: BrowserMode = "conflicts" if self.session else "diff"
        self.available: dict[str, TreeEntry] = {}
        self.records: dict[Path, ConflictFile] = {}
        self.shown_repo = review.repo
        self.related_worktree: Repository | None = None

    def contents(self) -> ComposeResult:
        yield Static(id="browser-modes")
        yield Static(id="browser-directory", markup=False)
        field = Input(placeholder="Filter files", value=self.saved.filter, id="browser-filter")
        field.display = bool(self.saved.filter)
        yield field
        yield SelectList(self.saved, id="browser-files")

    async def on_mount(self) -> None:
        active = ["conflicts", "diff", "staged", "unstaged", "main checkout"] if self.session else ["diff", "main checkout"]
        self.modes = [mode for mode in ("conflicts", "diff", "staged", "unstaged", "main checkout", "worktree") if mode in active]
        if self.session:
            if self.gait.view.primary != self.session.repo.root:
                self.related_worktree = self.session.repo
            else:
                branch = self.session.state.branch
                tree = next((tree for tree in await self.session.repo.worktrees() if tree.branch == branch), None)
                if tree is not None and tree.path.is_dir() and tree.path != self.gait.view.primary:
                    self.related_worktree = await Repository.open(tree.path)
        if self.related_worktree:
            self.modes.append("worktree")
        if self.saved.browser_mode in self.modes:
            self.mode = next(mode for mode in self.modes if mode == self.saved.browser_mode)
        await self.refresh_files()

    def on_screen_resume(self, event: ScreenResume) -> None:
        if self.is_mounted and self.modes:
            self.run_worker(self.refresh_files(), group="browser-files", exclusive=True)

    @property
    def tree_mode(self) -> bool:
        return self.mode in {"main checkout", "worktree"}

    @property
    def directory(self) -> Path:
        if not self.saved.directory:
            return Path()
        directory = Path(self.saved.directory)
        return directory if not directory.is_absolute() and ".." not in directory.parts else Path()

    @property
    def chosen(self) -> TreeEntry | None:
        return self.available.get(self.saved.selection or "")

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "parent":
            return self.tree_mode
        if action == "whole":
            return not self.tree_mode and self.session is not None
        return True

    def binding_label(self, action: str, default: str) -> str:
        return "edit" if action == "edit_file" and self.tree_mode else default

    async def refresh_files(self) -> None:
        self.saved.browser_mode = self.mode
        self.records = {file.path: file for file in await self.session.files()} if self.session else {}
        self.shown_repo = self.session.repo if self.session else self.review.repo
        if self.mode == "main checkout":
            self.shown_repo = await Repository.open(self.gait.view.primary)
        elif self.mode == "worktree" and self.related_worktree:
            self.shown_repo = self.related_worktree
        tabs = Text(" ")
        for mode in self.modes:
            label = f"commit {self.review.tip[:7]}" if self.session is None and mode == "diff" else mode
            tabs.append(f"[{label}]" if mode == self.mode else label, style="reverse" if mode == self.mode else "")
            tabs.append("  ")
        if self.session:
            tabs.append("✗ unresolved  ", style=DANGER)
            tabs.append("✎ edited  ", style="yellow")
            tabs.append("✓ resolved", style=PASEO)
        self.query_one("#browser-modes", Static).update(tabs)

        rows: list[Row] = []
        self.available = {}
        if self.tree_mode:
            await self.add_tree_rows(rows)
        else:
            await self.add_diff_rows(rows)

        needle = self.saved.filter.casefold()
        if needle:
            rows = [row for row in rows if needle in row.label.plain.casefold() or row.key == "dir:.."]
        if not rows:
            rows = [Row("empty", Text("No files match this view.", style="dim"), False)]
        self.listing.set_rows(rows)
        self.refresh_bindings()

    async def add_tree_rows(self, rows: list[Row]) -> None:
        output = await self.shown_repo.git.text("ls-files", "-z", "--cached", "--others", "--exclude-standard")
        entries = build_tree_rows((Path(name) for name in output.split("\0") if name), self.directory)
        path = self.shown_repo.root / self.directory
        try:
            display = Path("~") / path.relative_to(Path.home())
        except ValueError:
            display = path
        self.query_one("#browser-directory", Static).update(f" {display}/\n")
        for entry in entries:
            if entry.label == "..":
                key = "dir:.."
            else:
                key = f"dir:{entry.path}" if entry.directory else str(entry.path)
            self.available[key] = entry
            rows.append(Row(key, self.file_label(entry.path, entry.label, None, directory=entry.directory)))

    async def add_diff_rows(self, rows: list[Row]) -> None:
        self.query_one("#browser-directory", Static).update("")
        status = await self.shown_repo.status() if self.session else None
        changed = {item.path: item for item in self.review.files}
        if self.session:
            visible = set(changed) | set(self.records)
        else:
            visible = set(changed)
        if self.mode == "conflicts":
            visible = {path for path, record in self.records.items() if record.unmerged}
        elif status is not None and self.mode == "staged":
            visible = {entry.path for entry in status.entries if entry.index not in {".", "?"} and not entry.unmerged}
        elif status is not None and self.mode == "unstaged":
            visible = {entry.path for entry in status.entries if entry.worktree != "."}
        for path in sorted(visible):
            key = path.as_posix()
            self.available[key] = TreeEntry(path, key, False)
            rows.append(Row(key, self.file_label(path, key, changed.get(path))))

    def file_label(self, path: Path, label: str, change: FileChange | None, *, directory: bool = False) -> Text:
        record = self.records.get(path)
        if not directory and record:
            if record.externally_edited or record.record.current.whole == "edited" or any(r.choice == "edited" for r in record.record.current.choices.values()):
                label, color = f"{label} ✎", "yellow"
            elif record.unmerged:
                label, color = f"{label} ✗", DANGER
            else:
                label, color = f"{label} ✓", PASEO
        else:
            color = MAIN if directory else ""
        if self.tree_mode:
            return Text(label, style=color)
        row = column(label, 34, color)
        if record and record.unmerged:
            row.append_text(column(f"{record.unresolved_hunks}/{len(record.document.hunks)} hunks open", 20, "dim"))
        if change is not None:
            if change.added is None or change.removed is None:
                row.append("binary", style="dim")
            else:
                row.append(f"+{change.added}", style=PASEO if change.added else "dim")
                row.append(" ")
                row.append(f"−{change.removed}", style=DANGER if change.removed else "dim")
        return row

    async def action_mode(self, offset: int) -> None:
        if not self.modes:
            return
        position = self.modes.index(self.mode)
        self.mode = self.modes[(position + offset) % len(self.modes)]
        await self.refresh_files()
        self.gait.persist_ui()

    async def action_open(self) -> None:
        entry = self.chosen
        if not entry:
            self.reason("There is no file selected.")
        elif entry.directory:
            self.saved.directory = entry.path.as_posix()
            await self.refresh_files()
        elif self.tree_mode:
            self.gait.push_screen(SourceView(self.shown_repo, entry.path, self.review, self.session))
        elif self.session and entry.path in self.records:
            from gait.ui.screens.hunks import HunkView

            self.gait.push_screen(HunkView(self.session, await self.session.file(entry.path)))
        elif not self.session and self.review.details:
            await self.gait.show_patch(self.review.details, entry.path)
        else:
            await self.gait.view_original(self.review, self.session, entry.path)

    async def action_whole(self) -> None:
        if self.chosen and self.session and self.chosen.path in self.records:
            await self.gait.whole_file(self, self.session, self.chosen.path)
        else:
            self.reason("Choose an unresolved or resolved conflict file.")

    async def action_edit_file(self) -> None:
        if self.chosen and not self.chosen.directory:
            await self.gait.edit_repository_file(self, self.shown_repo, self.chosen.path, self.session)
        else:
            self.reason("Choose a file to edit.")

    async def action_parent(self) -> None:
        self.saved.directory = self.directory.parent.as_posix()
        await self.refresh_files()

    def action_filter(self) -> None:
        field = self.query_one("#browser-filter", Input)
        field.display = True
        field.focus()

    async def on_input_changed(self, event: Input.Changed) -> None:
        self.saved.filter = event.value
        await self.refresh_files()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.set_focus(None)
        self.gait.persist_ui()

    def action_back(self) -> None:
        field = self.query_one("#browser-filter", Input)
        if field.has_focus:
            self.set_focus(None)
            field.display = bool(field.value)
        else:
            super().action_back()
