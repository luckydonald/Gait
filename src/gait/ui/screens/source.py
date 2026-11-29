"""S16 viewer for files in either checkout."""

from pathlib import Path
from typing import ClassVar

from rich.syntax import Syntax
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.widgets import Input, Static

from gait.core.conflicts.files import file_target, read_image, text_content
from gait.core.conflicts.review import Review
from gait.core.conflicts.session import ConflictSession
from gait.core.git.repo import Repository
from gait.ui.screens.base import BACK
from gait.ui.screens.scrolling import ScrollScreen


class SourceView(ScrollScreen):
    screen_id = "S16"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("slash", "search", "search", key_display="/"),
        Binding("h", "syntax", "syntax highlighting"),
        Binding("E", "edit_file", "open in editor", key_display="E"),
        Binding("d", "changed", "diff view"),
        BACK,
    ]

    def __init__(self, repo: Repository, path: Path, review: Review, session: ConflictSession | None) -> None:
        super().__init__()
        self.repo = repo
        self.file_path = path
        self.review = review
        self.session = session
        self.content = text_content(read_image(file_target(repo, path)))
        self.highlight = True
        self.changed = any(file.path == path for file in review.files)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return action != "changed" or self.changed

    def contents(self) -> ComposeResult:
        label = str(self.file_path)
        if not self.changed:
            label += "   (unchanged in this commit)"
        yield Static(" " + label, markup=False)
        search = Input(placeholder="Search file", id="source-search")
        search.display = False
        yield search
        with VerticalScroll(id="viewport"):
            yield Static(self.render_code(), id="source-code")

    def render_code(self) -> Syntax | Text:
        code = self.content
        if code is None:
            return Text(" Binary, symlink or missing file.")
        if self.highlight:
            return Syntax(code, Syntax.guess_lexer(self.file_path.name, code), line_numbers=True, background_color="default")
        return Text("\n".join(f"{i:>4}  {line}" for i, line in enumerate(code.splitlines(), 1)), no_wrap=True)

    def action_syntax(self) -> None:
        self.highlight = not self.highlight
        self.query_one("#source-code", Static).update(self.render_code())

    def action_search(self) -> None:
        field = self.query_one("#source-search", Input)
        field.display = True
        field.focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        field = self.query_one("#source-search", Input)
        field.display = False
        self.set_focus(None)
        if not self.content or not event.value:
            return
        needle = event.value.casefold()
        lines = self.content.splitlines()
        offsets = [index for index, line in enumerate(lines) if needle in line.casefold()]
        if not offsets:
            self.reason("No line matches the search.")
            return
        position = next((index for index in offsets if index > self.viewport.scroll_y), offsets[0])
        self.viewport.scroll_to(y=position, animate=False, immediate=True)

    def action_back(self) -> None:
        field = self.query_one("#source-search", Input)
        if field.has_focus:
            field.display = False
            self.set_focus(None)
        else:
            super().action_back()

    async def action_edit_file(self) -> None:
        await self.gait.edit_repository_file(self, self.repo, self.file_path, self.session)

    async def action_changed(self) -> None:
        await self.gait.view_original(self.review, self.session, self.file_path)
