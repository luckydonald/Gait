"""Shared rendering helpers for commit lists and details."""

from datetime import datetime

from rich.text import Text

from gait.core.git.details import CommitDetails
from gait.core.git.repo import Commit
from gait.core.shorten import cell_width, take_cells
from gait.ui.theme import SHA


def column(text: str | Text, width: int, style: str = "") -> Text:
    if isinstance(text, str):
        clipped = text if cell_width(text) <= width else take_cells(text, width - 1) + "…"
        return Text().append(clipped + " " * (width - cell_width(clipped)), style=style)
    result = Text(style=style)
    if cell_width(text.plain) > width:
        clipped = take_cells(text.plain, width - 1)
        result.append_text(text[:len(clipped)]).append("…")
    else:
        result.append_text(text)
    result.pad_right(max(0, width - cell_width(result.plain)))
    return result


def commit_label(commit: Commit, *, full: bool = False, dim: bool = False) -> Text:
    line = Text().append(commit.short, style=SHA)
    line.append(f"  {commit.date[5:]}")
    if full:
        line.append(f" {commit.authored_at[11:16]}  ")
        line.append_text(column(commit.author, 14))
    line.append(f"  {commit.subject}")
    if dim:
        line.stylize_before("dim")
    return line


def detail_heading(details: CommitDetails) -> tuple[Text, Text]:
    commit = details.commit
    heading = Text(f" {commit.sha[:8]}  ", style=SHA)
    heading.append(commit.subject, style="bold white")
    when = datetime.fromisoformat(commit.authored_at).strftime("%Y-%m-%d %H:%M %z")
    parents = ", ".join(parent[:7] for parent in commit.parents)
    metadata = Text(f" {commit.author} · {when}" + (f" · parent {parents}" if parents else ""), style="dim")
    return heading, metadata
