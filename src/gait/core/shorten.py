"""Compact labels for worktrees, branches, and backup tags."""

from os.path import relpath
from pathlib import Path
from unicodedata import category, east_asian_width


def cell_width(text: str) -> int:
    return sum(
        0 if category(char) in {"Mn", "Me", "Cf"} else 2 if east_asian_width(char) in {"W", "F"} else 1
        for char in text
    )


def shortest_path(path: Path, base: Path | None = None) -> str:
    candidates = [relpath(path, base)] if base is not None else []
    candidates.append(str(path))
    home = Path.home()
    if path.is_relative_to(home):
        relative = path.relative_to(home)
        candidates.append("~/" if relative == Path() else f"~/{relative}")
    return min(candidates, key=cell_width)


def take_cells(text: str, limit: int) -> str:
    width = 0
    for offset, char in enumerate(text):
        width += cell_width(char)
        if width > limit:
            return text[:offset]
    return text


def shorten_branch(name: str, width: int) -> str:
    if cell_width(name) <= width:
        return name
    if width <= 1:
        return "…" if width == 1 else ""
    if name.startswith("bak/"):
        return take_cells(name, width - 1) + "…"
    prefix, slash, tail = name.rpartition("/")
    if slash and cell_width(tail) + 2 <= width:
        prefix_tail = take_cells((prefix + "/")[::-1], width - cell_width(tail) - 1)[::-1]
        return f"…{prefix_tail}{tail}"
    marker = "…/" if slash and width >= 5 else ""
    fragment = tail if slash else name
    remaining = width - cell_width(marker) - 1
    first = take_cells(fragment, (remaining + 1) // 2)
    last = take_cells(fragment[::-1], remaining - cell_width(first))[::-1]
    return f"{marker}{first}…{last}"


def shorten_role(name: str, role: str, width: int) -> str:
    suffix = f" ({role})"
    return shorten_branch(name, width - cell_width(suffix)) + suffix


def shorten_worktree(label: str, width: int) -> str:
    if cell_width(label) <= width:
        return label
    compact = label.replace("⌂ worktree ", "⌂ ", 1)
    if cell_width(compact) <= width:
        return compact
    if width <= 0:
        return ""
    return take_cells(compact, width - 1) + "…"
