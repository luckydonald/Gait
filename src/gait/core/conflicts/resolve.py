"""Pure hunk choices and composition of a resolved file."""

from difflib import SequenceMatcher

from gait.core.conflicts.models import Choice, HunkResolution
from gait.core.conflicts.parse import Document, Hunk
from gait.core.prompt_merge import merge_prompts


def combine(first: tuple[str, ...], second: tuple[str, ...]) -> tuple[str, ...]:
    output: list[str] = []
    for tag, first_start, first_end, second_start, second_end in SequenceMatcher(
        None, first, second, autojunk=False,
    ).get_opcodes():
        output.extend(first[first_start:first_end])
        if tag != "equal":
            output.extend(second[second_start:second_end])
    return tuple(output)


def resolve_hunk(hunk: Hunk, choice: Choice, edited: tuple[str, ...] = ()) -> HunkResolution:
    if choice == "main":
        return HunkResolution(choice=choice, lines=hunk.main)
    if choice == "branch":
        return HunkResolution(choice=choice, lines=hunk.branch)
    if choice == "edited":
        return HunkResolution(choice=choice, lines=edited)
    first, second = (hunk.main, hunk.branch) if choice == "main-first" else (hunk.branch, hunk.main)
    if hunk.ancestor is not None:
        result = merge_prompts("".join(hunk.ancestor), "".join(first), "".join(second))
        if not result.conflicts:
            return HunkResolution(choice=choice, lines=tuple(result.text.splitlines(keepends=True)))
    return HunkResolution(choice=choice, lines=combine(first, second))


def render_resolution(document: Document, choices: dict[int, HunkResolution]) -> str:
    output: list[str] = []
    for part in document.segments:
        if isinstance(part, Hunk):
            resolved = choices.get(part.number)
            output.extend(resolved.lines if resolved else part.raw)
        else:
            output.extend(part.lines)
    return "".join(output)
