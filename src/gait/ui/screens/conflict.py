"""S06 conflict overview and continuation controls."""

from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.events import ScreenResume
from textual.widgets import Static

from gait.core.conflicts.review import Review
from gait.core.conflicts.session import ConflictFile, ConflictSession
from gait.ui.screens.base import BACK
from gait.ui.screens.scrolling import ScrollScreen
from gait.ui.theme import BRANCH, DANGER, MAIN, OPERATION, PASEO, SHA
from gait.ui.widgets.chrome import BindingLabels
from gait.ui.widgets.commit_text import column


class ConflictOverview(BindingLabels, ScrollScreen):
    screen_id = "S06"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "browse", "browse files", key_display="⏎"),
        Binding("o", "original", "original commit diff"),
        Binding("e", "edit_message", "edit message"),
        Binding("C", "continue_mode", "continue mode", key_display="C"),
        Binding("A", "abort_run", "abort…", key_display="A"),
        Binding("n", "continue_run", "continue rebase"),
        BACK,
    ]

    def __init__(self, session: ConflictSession, review: Review, files: list[ConflictFile]) -> None:
        super().__init__()
        self.session = session
        self.review = review
        self.files = files

    @property
    def can_continue(self) -> bool:
        return not any(file.unmerged for file in self.files)

    def binding_label(self, action: str, default: str) -> str:
        if action == "continue_run":
            return f"{'Continue' if self.can_continue else 'continue'} {self.session.state.kind}"
        return default

    def binding_tone(self, action: str) -> str:
        if action == "continue_run":
            return f"bold {PASEO}" if self.can_continue else "dim"
        return ""

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "scroll_edge":
            return False
        return True

    def contents(self) -> ComposeResult:
        yield Static(self.conflict_title())
        yield Static(self.commit_info(), id="conflict-message")
        with VerticalScroll(id="viewport"):
            yield Static(id="conflict-files")

    def conflict_title(self) -> Text:
        state = self.session.state
        text = Text(" CONFLICT   ", style="bold")
        if state.adopted:
            text.append(f"git {state.kind} (started outside Gait)", style="not bold")
            return text
        step = state.kind if state.kind == "merge" else f"{state.kind} commit {state.index + 1} of {len(state.commits)}"
        text.append(f"{step:<25} ", style="not bold")
        roles = self.session.roles
        text.append(f"{roles.branch} (branch)", style=f"not bold {BRANCH}")
        text.append("  ──into──▶  " if state.kind == "merge" else "  ──onto──▶  ", style="not bold")
        text.append(f"{roles.main} ({roles.main_role})", style=f"not bold {MAIN}")
        return text

    def commit_info(self) -> Text:
        text = Text("\n")
        commit = self.review.details.commit if self.review.details else None
        if commit is not None:
            text.append(" Commit    ")
            text.append(commit.sha[:8], style=SHA)
            edit = self.session.state.edits.get(self.session.step)
            subject = edit.message.split("\n", 1)[0] if edit and edit.message is not None else commit.subject
            text.append(f"   {subject}")
            if edit and edit.message is not None:
                text.append("   ✎ message edited", style=OPERATION)
            author = edit.author_name if edit and edit.author_name else commit.author
            date = edit.author_date if edit and edit.author_date else f"{commit.date} {commit.authored_at[11:16]}"
            text.append(f"\n Author    {author} · {date}\n")
            if edit and edit.committer_name:
                text.append(f" Committer {edit.committer_name} · {edit.committer_date or ''}\n", style=OPERATION)
            text.append("\n")
        else:
            commits = self.session.state.commits
            text.append(f" Merging {len(commits)} commits: ")
            text.append(" ".join(sha[:7] for sha in commits), style=SHA)
            edit = self.session.state.edits.get("merge")
            if edit and edit.message is not None:
                subject = edit.message.split("\n", 1)[0]
                text.append(f"\n {subject}   ✎ message edited", style=OPERATION)
            text.append("\n\n")
        return text

    def refresh_message(self) -> None:
        self.query_one("#conflict-message", Static).update(self.commit_info())

    def on_mount(self) -> None:
        self.update_files()

    def on_screen_resume(self, event: ScreenResume) -> None:
        if self.is_mounted:
            self.run_worker(self.refresh_files(), group="conflict-files", exclusive=True)

    async def refresh_files(self) -> None:
        self.files = await self.session.files()
        self.update_files()

    def update_files(self) -> None:
        by_path = {file.path: file for file in self.files}
        paths = set(by_path) | {file.path for file in self.review.files}
        unresolved = sum(file.unmerged for file in self.files)
        text = Text(" Files of this commit".ljust(60))
        text.append(f"{unresolved} ✗", style=DANGER)
        text.append(" · ")
        text.append(f"{len(paths) - unresolved} ✓\n", style=PASEO)
        notes = self.session.state.prompt_notes.get(self.session.step, {})
        for path in sorted(paths, key=lambda path: (not (path in by_path and by_path[path].unmerged), path)):
            file = by_path.get(path)
            changed = file is not None and file.unmerged
            icon = "✗" if changed else "✓"
            text.append("   ")
            text.append_text(column(f"{path} {icon}", 33, DANGER if changed else PASEO))
            if changed and file:
                count = file.unresolved_hunks
                if count:
                    message = f"{count} {'hunk' if count == 1 else 'hunks'} conflicting"
                else:
                    message = "whole-file resolution needed"
                text.append(message, style=DANGER)
                if file.applied_lines:
                    text.append(f" · {file.applied_lines} applied", style=PASEO)
            elif path.as_posix() in notes:
                text.append(f"auto-merged: {notes[path.as_posix()]} lines appended", style=PASEO)
            else:
                text.append("resolved" if file else "applied cleanly")
            text.append("\n")
        self.query_one("#conflict-files", Static).update(text)
        self.refresh_bindings()

    def action_browse(self) -> None:
        from gait.ui.screens.browser import FileBrowser

        self.gait.push_screen(FileBrowser(self.review, self.session))

    async def action_original(self) -> None:
        first = next((file.path for file in self.files if file.unmerged), None)
        await self.gait.view_original(self.review, self.session, first)

    async def action_edit_message(self) -> None:
        await self.gait.edit_conflict_message(self)

    def action_continue_mode(self) -> None:
        self.gait.leave_for_continue()

    def action_abort_run(self) -> None:
        self.gait.confirm_abort(self.gait.abort_confirmed)

    async def action_continue_run(self) -> None:
        await self.gait.continue_conflict(self)
