"""Merge append-oriented AI prompt logs with ordinary diff3 conflicts for overlapping changes."""

from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import PurePath
from typing import Literal

type Side = Literal["main", "branch"]

PROMPT_LOGS = frozenset({("ai", "prompt.md"), ("ai", "query.md")})


def is_prompt_log(path: PurePath) -> bool:
    """True for `ai/prompt.md` and the legacy `ai/query.md`, also inside subprojects like `sync_todo/ai/prompt.md`."""
    return tuple(path.parts[-2:]) in PROMPT_LOGS


@dataclass(frozen=True, slots=True)
class Edit:
    start: int
    end: int
    lines: tuple[str, ...]
    side: Side


@dataclass(frozen=True, slots=True)
class PromptMerge:
    text: str
    conflicts: int
    appended_lines: int


def edits(base: list[str], other: list[str], side: Side) -> tuple[list[Edit], tuple[str, ...]]:
    changes: list[Edit] = []
    append: tuple[str, ...] = ()
    for tag, start, end, other_start, other_end in SequenceMatcher(None, base, other, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        replacement = tuple(other[other_start:other_end])
        if start == end == len(base):
            append = replacement
        else:
            changes.append(Edit(start, end, replacement, side))
    return changes, append


def intersect(left: Edit, right: Edit) -> bool:
    if left.start == left.end == right.start == right.end:
        return True
    return left.start < right.end and right.start < left.end


def groups(changes: list[Edit]) -> list[list[Edit]]:
    combined: list[list[Edit]] = []
    for change in sorted(changes, key=lambda edit: (edit.start, edit.end)):
        if combined and any(intersect(previous, change) for previous in combined[-1]):
            combined[-1].append(change)
        else:
            combined.append([change])
    return combined


def render_slice(base: list[str], start: int, end: int, changes: list[Edit], side: Side) -> list[str]:
    result: list[str] = []
    cursor = start
    for edit in changes:
        if edit.side != side:
            continue
        result.extend(base[cursor:edit.start])
        result.extend(edit.lines)
        cursor = edit.end
    result.extend(base[cursor:end])
    return result


def normalized(lines: list[str]) -> list[str]:
    return ["".join(line.split()) for line in lines]


def diff3(main: list[str], base: list[str], branch: list[str]) -> str:
    def section(lines: list[str]) -> str:
        text = "".join(lines)
        return text + "\n" if text and not text.endswith("\n") else text

    return (
        "<<<<<<< main\n" + section(main) + "||||||| base\n" + section(base)
        + "=======\n" + section(branch) + ">>>>>>> branch\n"
    )


def merge_prompts(base: str, main: str, branch: str) -> PromptMerge:
    base_lines = base.splitlines(keepends=True)
    main_edits, main_append = edits(base_lines, main.splitlines(keepends=True), "main")
    branch_edits, branch_append = edits(base_lines, branch.splitlines(keepends=True), "branch")
    output: list[str] = []
    cursor = conflicts = 0
    for group in groups(main_edits + branch_edits):
        start, end = group[0].start, max(edit.end for edit in group)
        output.extend(base_lines[cursor:start])
        ancestor = base_lines[start:end]
        left = render_slice(base_lines, start, end, group, "main")
        right = render_slice(base_lines, start, end, group, "branch")
        if right == ancestor or left == right:
            output.extend(left)
        elif left == ancestor or normalized(left) == normalized(right):
            output.extend(right)
        else:
            if output and not output[-1].endswith("\n"):
                output.append("\n")
            output.append(diff3(left, ancestor, right))
            conflicts += 1
        cursor = end
    output.extend(base_lines[cursor:])
    output.extend(main_append)
    appended = 0
    if branch_append and branch_append != main_append:
        if main_append and not main_append[-1].endswith("\n"):
            output.append("\n")
        output.extend(branch_append)
        appended = len(branch_append)
    return PromptMerge("".join(output), conflicts, appended)
