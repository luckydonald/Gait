"""S22 and S22a cherry-pick setup."""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, cast

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

from gait.core.git.repo import Branch, Commit, Remote, Repository
from gait.core.state import ConflictMode, ScreenState
from gait.core.transfer import clone_target
from gait.ui.dialogs.path_picker import PathPicker
from gait.ui.dialogs.picker import PickerDialog
from gait.ui.theme import BRANCH, DANGER, MAIN, SHA
from gait.ui.widgets.chrome import BindingLabels, KeyFooter
from gait.ui.widgets.select_list import Row, SelectList

if TYPE_CHECKING:
    from gait.ui.app import GaitApp


@dataclass(frozen=True, slots=True)
class CherryRequest:
    repository: Repository
    branch: Branch
    commits: tuple[Commit, ...]
    mode: ConflictMode
    cross_repo: bool
    ask_to_push: bool


class CherryDialog(BindingLabels, ModalScreen[CherryRequest | None]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("up", "move(-1)", "navigate", key_display="↑↓"),
        Binding("down", "move(1)", "navigate", key_display="↑↓"),
        Binding("enter", "choose", "start cherry-pick", key_display="⏎"),
        Binding("e", "change", "change"),
        Binding("shift+up", "reorder(-1)", "reorder", key_display="⇧↑↓"),
        Binding("shift+down", "reorder(1)", "reorder", key_display="⇧↑↓"),
        Binding("left,right", "toggle_option", "conflict mode", key_display="←→"),
        Binding("escape", "cancel", "cancel", key_display="esc"),
    ]

    def __init__(
        self, repo: Repository, source: Branch, commits: tuple[Commit, ...],
        choices: list[Branch], remotes: list[Remote], main: str, *, cross_repo: bool,
    ) -> None:
        super().__init__(classes="gait-modal")
        self.source_repo = repo
        self.target_repo = repo
        self.source = source
        self.commits = list(commits)
        self.options = choices
        self.remotes = remotes
        self.main = main
        self.cross_repo = cross_repo
        self.state = ScreenState(selection="start")
        self.push_afterwards = True
        self.remote_name = remotes[0].name if cross_repo and remotes else ""
        self.destination = self.default_branch()
        self.target_name = self.remote_name or ("Choose a repository" if cross_repo else repo.root.name)

    @property
    def gait(self) -> GaitApp:
        return cast("GaitApp", self.app)  # pyright: ignore[reportUnknownMemberType]

    def branch_options(self) -> list[Branch]:
        if self.remote_name:
            return [branch for branch in self.options if branch.remote and branch.name.startswith(self.remote_name + "/")]
        return [branch for branch in self.options if not branch.remote and (self.cross_repo or branch.ref != self.source.ref)]

    def default_branch(self) -> Branch | None:
        choices = self.branch_options()
        return next((branch for branch in choices if branch.name == self.main), choices[0] if choices else None)

    @property
    def listing(self) -> SelectList:
        return self.query_one(SelectList)

    def compose(self) -> ComposeResult:
        frame = Vertical(classes="picker-frame resume-frame")
        suffix = " to another repo" if self.cross_repo else ""
        frame.border_title = f"Cherry-pick {len(self.commits)} commits{suffix}"
        with frame:
            yield SelectList(self.state, id="picker-list")
            yield Static(id="cherry-message", markup=False)
        yield KeyFooter()

    def on_mount(self) -> None:
        self.redraw_rows()

    def redraw_rows(self) -> None:
        rows: list[Row] = []
        if self.cross_repo:
            rows.extend([
                Row("target", Text(f"target   {self.target_name}" + (" (remote)" if self.remote_name else ""))),
                Row("path", Text("+ other path or URL…")),
            ])
        branch = self.destination.name if self.destination else "Choose a branch"
        label = "branch" if self.cross_repo else "Onto"
        role = "main" if branch == self.main and not self.cross_repo else "destination"
        rows.append(Row("branch", Text(f"{label:<9}").append(f"{branch} ({role})", style=MAIN)))
        if self.cross_repo:
            rows.append(Row("description", Text("Apply as patches, authorship and dates kept", style="dim"), False))
        rows.append(Row("space", Text(), False))
        for index, commit in enumerate(self.commits, 1):
            line = Text("Order    " if index == 1 else "         ")
            line.append(f"{index}  {commit.short}", style=SHA)
            line.append(f"  {commit.subject}")
            rows.append(Row(commit.sha, line))
        if self.cross_repo:
            choice = "(•) ask to push   ( ) keep as local branch only" if self.push_afterwards else "( ) ask to push   (•) keep as local branch only"
            rows.append(Row("after", Text("Afterwards   " + choice)))
        conflict = (
            "(•) direct editor  ( ) continue mode" if self.gait.ui_state.conflict_mode == "direct"
            else "( ) direct editor  (•) continue mode"
        )
        rows.append(Row("mode", Text("On conflicts  " + conflict), False))
        rows.append(Row("start", Text("➤ Start cherry-pick", style=BRANCH)))
        self.listing.set_rows(rows)
        self.refresh_bindings()

    def binding_label(self, action: str, default: str) -> str:
        if action not in {"choose", "change"}:
            return default
        return {
            "target": "choose repository", "path": "choose path or URL", "branch": "choose branch",
            "after": "change push preference", "start": "start cherry-pick",
        }.get(self.state.selection or "", default)

    def action_move(self, amount: int) -> None:
        self.listing.move(amount)
        self.refresh_bindings()

    def action_reorder(self, direction: int) -> None:
        current = next((index for index, commit in enumerate(self.commits) if commit.sha == self.state.selection), None)
        if current is None:
            return
        target = current + direction
        if 0 <= target < len(self.commits):
            self.commits[current], self.commits[target] = self.commits[target], self.commits[current]
            self.redraw_rows()

    def action_toggle_option(self) -> None:
        if self.state.selection == "after":
            self.push_afterwards = not self.push_afterwards
        else:
            self.gait.toggle_conflict_mode()
        self.redraw_rows()

    async def action_change(self) -> None:
        if self.state.selection != "start":
            await self.action_choose()

    async def action_choose(self) -> None:
        match self.state.selection:
            case "target":
                choices = [(remote.name, Text(f"{remote.name} (remote)")) for remote in self.remotes]
                choices.extend((str(path), Text(f"{path} (local path)")) for path in self.gait.ui_state.recent_repositories)
                choices.append(("", Text("+ other path or URL…")))
                self.gait.push_screen(PickerDialog("Choose target repository", choices, self.remote_name or None), self.set_target)
            case "path":
                self.gait.push_screen(PathPicker(self.source_repo.root), self.set_path)
            case "branch":
                choices = [
                    (branch, Text(f"{branch.name} ({'main' if branch.name == self.main and not self.cross_repo else 'dest.'})"))
                    for branch in self.branch_options()
                ]
                if choices:
                    title = "Choose target branch" if self.cross_repo else "Choose cherry-pick destination"
                    self.gait.push_screen(PickerDialog(title, choices, self.destination), self.set_branch)
                else:
                    self.fail("Choose a repository with an available branch.")
            case "after":
                self.action_toggle_option()
            case "start":
                if self.destination is None or (self.cross_repo and self.target_name == "Choose a repository"):
                    self.fail("Choose a target repository and branch.")
                    return
                self.dismiss(CherryRequest(
                    self.target_repo, self.destination, tuple(self.commits), self.gait.ui_state.conflict_mode,
                    self.cross_repo, self.push_afterwards,
                ))
            case _:
                self.fail("Select the start row when the commit order is ready.")

    async def set_target(self, value: str | None) -> None:
        if value is None:
            return
        if not value:
            self.gait.push_screen(PathPicker(self.source_repo.root), self.set_path)
        elif any(remote.name == value for remote in self.remotes):
            self.target_repo = self.source_repo
            self.options = await self.source_repo.branches()
            self.remote_name = self.target_name = value
            self.destination = self.default_branch()
            self.redraw_rows()
        else:
            await self.set_path(value)

    async def set_path(self, value: str | None) -> None:
        if not value:
            return
        try:
            if "://" in value or value.startswith("git@"):
                repo = await clone_target(self.source_repo, value)
                self.remote_name = "origin"
                self.target_name = "origin (cloned target)"
            else:
                repo = await Repository.open(Path(value))
                self.remote_name = ""
                self.target_name = str(repo.root)
                recent = self.gait.ui_state.recent_repositories
                self.gait.ui_state.recent_repositories = [repo.root, *(path for path in recent if path != repo.root)][:5]
                self.gait.persist_ui()
            self.options = await repo.branches()
        except (OSError, RuntimeError, ValueError) as error:
            self.fail(str(error))
            return
        self.target_repo = repo
        self.destination = self.default_branch()
        self.redraw_rows()

    def set_branch(self, branch: Branch | None) -> None:
        if branch is not None:
            self.destination = branch
            self.redraw_rows()

    def fail(self, message: str) -> None:
        self.query_one("#cherry-message", Static).update(Text(f" ! {message}", style=DANGER))

    def action_cancel(self) -> None:
        self.dismiss(None)
