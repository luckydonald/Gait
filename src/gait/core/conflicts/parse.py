"""Parse Git conflict markers and annotate changes that Git already applied."""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

OPEN = re.compile(r"^(<{7,})(?:[ \t].*)?$")
ORPHAN = re.compile(r"^(?:>{7,}|\|{7,})(?:[ \t].*)?$")


@dataclass(frozen=True, slots=True)
class Plain:
    lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Applied:
    lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Hunk:
    number: int
    main: tuple[str, ...]
    ancestor: tuple[str, ...] | None
    branch: tuple[str, ...]
    raw: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Document:
    segments: tuple[Plain | Applied | Hunk, ...]
    malformed: bool = False

    @property
    def hunks(self) -> tuple[Hunk, ...]:
        return tuple(part for part in self.segments if isinstance(part, Hunk))


def marker(line: str, symbol: str, size: int, *, labelled: bool = True) -> bool:
    tag = symbol * size
    content = line.rstrip("\r\n")
    if not labelled:
        return content == tag
    return content == tag or content.startswith((tag + " ", tag + "\t"))


def parse_hunk(lines: tuple[str, ...], start: int, size: int, number: int) -> tuple[Hunk, int] | None:
    ancestor_at = divider = None
    for position in range(start + 1, len(lines)):
        line = lines[position]
        if marker(line, "<", size):
            return None
        if marker(line, "|", size) and ancestor_at is None and divider is None:
            ancestor_at = position
        elif marker(line, "=", size, labelled=False) and divider is None:
            divider = position
        elif marker(line, ">", size):
            if divider is None:
                return None
            main_end = divider if ancestor_at is None else ancestor_at
            main = lines[start + 1:main_end]
            ancestor = None if ancestor_at is None else lines[ancestor_at + 1:divider]
            return Hunk(number, main, ancestor, lines[divider + 1:position], lines[start:position + 1]), position + 1
    return None


def parse_conflicts(text: str) -> Document:
    lines = tuple(text.splitlines(keepends=True))
    segments: list[Plain | Applied | Hunk] = []
    position = plain_start = 0
    number = 1
    malformed = False
    while position < len(lines):
        content = lines[position].rstrip("\r\n")
        match = OPEN.match(content)
        if match is None:
            malformed = malformed or ORPHAN.match(content) is not None
            position += 1
            continue
        parsed = parse_hunk(lines, position, len(match[1]), number)
        if parsed is None:
            malformed = True
            position += 1
            continue
        hunk, end = parsed
        if plain_start < position:
            segments.append(Plain(lines[plain_start:position]))
        segments.append(hunk)
        number += 1
        position = plain_start = end
    if plain_start < len(lines):
        segments.append(Plain(lines[plain_start:]))
    return Document(tuple(segments), malformed)


def annotate_applied(document: Document, main: str) -> Document:
    projection = [line for part in document.segments for line in (part.main if isinstance(part, Hunk) else part.lines)]
    changes = {
        offset
        for tag, _, _, start, end in SequenceMatcher(None, main.splitlines(keepends=True), projection, autojunk=False).get_opcodes()
        if tag in {"insert", "replace"}
        for offset in range(start, end)
    }
    output: list[Plain | Applied | Hunk] = []
    cursor = 0
    for part in document.segments:
        if isinstance(part, Hunk):
            cursor += len(part.main)
            output.append(part)
            continue
        start = 0
        while start < len(part.lines):
            applied = cursor + start in changes
            end = start + 1
            while end < len(part.lines) and ((cursor + end in changes) == applied):
                end += 1
            lines = part.lines[start:end]
            output.append(Applied(lines) if applied else Plain(lines))
            start = end
        cursor += len(part.lines)
    return Document(tuple(output), document.malformed)
