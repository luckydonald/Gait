"""Flatten changed paths into an indented tree for the split view."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FileTreeRow:
    label: str
    depth: int
    path: Path | None = None


def file_tree_rows(paths: Iterable[Path]) -> list[FileTreeRow]:
    return list(tree_rows(set(paths), Path(), 0))


def tree_rows(paths: set[Path], directory: Path, depth: int) -> Iterator[FileTreeRow]:
    groups: dict[str, set[Path]] = {}
    for path in paths:
        relative = path.relative_to(directory)
        groups.setdefault(relative.parts[0], set()).add(path)

    for group in (groups[name] for name in sorted(groups)):
        while group:
            paths_in_group = sorted(path.relative_to(directory).parts for path in group)
            first, last = paths_in_group[0], paths_in_group[-1]
            common = list(first)
            while last[:len(common)] != tuple(common):
                common.pop()
            section = Path(*common)
            path = directory / section
            if path in group:
                # A commit can replace a file with a directory of the same name.
                yield FileTreeRow(section.as_posix(), depth, path)
                group.remove(path)
            else:
                yield FileTreeRow(f"{section.as_posix()}/", depth)
                yield from tree_rows(group, path, depth + 1)
                break
