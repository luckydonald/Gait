"""Render plain, auto-applied, open and resolved parts of a conflict file."""

from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from rich.syntax import Syntax
from rich.text import Text

from gait.core.conflicts.parse import Applied, Hunk
from gait.core.conflicts.session import ConflictFile
from gait.core.roles import GitStage, Roles
from gait.ui.theme import BRANCH, DANGER, MAIN, PASEO


@dataclass(frozen=True, slots=True)
class MergeDrawing:
    text: Text
    positions: dict[int, int]


def choice_title(choice: str, roles: Roles) -> str:
    return {
        "main": roles.main,
        "branch": roles.branch,
        "main-first": f"both, {roles.main} first",
        "branch-first": f"both, {roles.branch} first",
        "edited": "edited",
    }.get(choice, choice)


def source_line(syntax: Syntax | None, line: str) -> Text:
    clean = line.rstrip("\r\n")
    if syntax is None:
        return Text(clean)
    highlighted = syntax.highlight(clean)
    return highlighted[:len(clean)]


def draw_merge(file: ConflictFile, roles: Roles, hunk_number: int, width: int, highlight: bool) -> MergeDrawing:
    text = Text(no_wrap=True, overflow="crop")
    offsets: dict[int, int] = {}
    line_number = 1
    screen_row = 0
    syntax = Syntax("", Syntax.guess_lexer(file.path.name), background_color="default") if highlight else None

    def output(line: Text, background: str = "") -> None:
        nonlocal screen_row
        if background:
            line.pad_right(max(0, width - line.cell_len))
            line.stylize_before(background)
        text.append_text(line)
        text.append("\n")
        screen_row += 1

    def frame(label: str, color: str, selected: bool, junction: str = "┌") -> None:
        line = Text(f"     {junction}─ {label} ", style=f"{'bold ' if selected else ''}{color}")
        line.append("─" * max(0, width - line.cell_len - 1))
        output(line)

    def code(source: str, number: int, *, symbol: str = " ", color: str = "", resolved: bool = False) -> Text:
        prefix = Text().append(f"{number:>4}", style="reverse" if resolved else "dim")
        prefix.append(f" │ {symbol} ", style=color)
        prefix.append_text(source_line(syntax, source))
        return prefix

    def side(hunk: Hunk, lines: tuple[str, ...], color: str) -> None:
        base = hunk.ancestor
        if base is None:
            for offset, line in enumerate(lines):
                output(code(line, line_number + offset, color=color))
            return
        for tag, base_start, base_end, new_start, new_end in SequenceMatcher(
            None, base, lines, autojunk=False,
        ).get_opcodes():
            if tag in {"delete", "replace"}:
                for offset, line in enumerate(base[base_start:base_end]):
                    output(code(line, line_number + base_start + offset, symbol="-", color=DANGER), "on #421717")
            if tag != "delete":
                for offset, line in enumerate(lines[new_start:new_end]):
                    added = tag in {"insert", "replace"}
                    output(
                        code(line, line_number + new_start + offset, symbol="+" if added else " ", color=PASEO if added else color),
                        "on #173a25" if added else "",
                    )

    for part in file.document.segments:
        if not isinstance(part, Hunk):
            for line in part.lines:
                label = Text(f"{line_number:>4}  ")
                label.append("✓  " if isinstance(part, Applied) else "   ", style=PASEO)
                label.append_text(source_line(syntax, line))
                if isinstance(part, Applied):
                    label.append(" " * max(2, width - label.cell_len - len(roles.branch) - 15))
                    label.append(f"applied from {roles.branch}", style=f"dim {PASEO}")
                output(label)
                line_number += 1
            continue

        offsets[part.number] = screen_row
        selected = part.number == hunk_number
        resolution = file.record.current.choices.get(part.number) if not file.externally_edited else None
        if resolution:
            frame(f"hunk {part.number} ✓ {choice_title(resolution.choice, roles)}", PASEO, selected)
            for line in resolution.lines:
                output(code(line, line_number, color=PASEO, resolved=True))
                line_number += 1
            output(Text("     └" + "─" * max(0, width - 7) + "┘", style=PASEO))
            continue
        frame(f"hunk {part.number} ── {roles.label(GitStage.MAIN)}", MAIN, selected)
        side(part, part.main, MAIN)
        frame(roles.label(GitStage.BRANCH), BRANCH, selected, "├")
        side(part, part.branch, BRANCH)
        output(Text("     └" + "─" * max(0, width - 7) + "┘", style=BRANCH))
        line_number += max(len(part.main), len(part.branch), 1)
    return MergeDrawing(text, offsets)


def resolution_preview(
    path: Path, hunk: Hunk, lines: tuple[str, ...], *, highlight: bool,
) -> Text:
    syntax = Syntax("", Syntax.guess_lexer(path.name), background_color="default") if highlight else None
    content = Text()
    for index, line in enumerate(lines, 1):
        color = MAIN if line in hunk.main and line not in hunk.branch else BRANCH if line in hunk.branch and line not in hunk.main else "dim"
        content.append(f" {index:>3}  │ ", style=color)
        content.append_text(source_line(syntax, line))
        content.append("\n")
    return content or Text(" (empty result)", style="dim")
