"""Conflict marker parsing, smart choices, staging and persistent undo."""

from pathlib import Path

import pytest

from gait.core.conflicts.models import Choice
from gait.core.conflicts.parse import Applied, Plain, annotate_applied, parse_conflicts
from gait.core.conflicts.resolve import render_resolution, resolve_hunk
from gait.core.conflicts.session import ConflictSession, stage_external_resolutions
from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.sequencer import Sequencer
from gait.core.state import StateStore
from tests.fixtures.demo_repo import DemoRepo
from tests.test_sequencer import plan_for

SMART = (
    'line above\n'
    '<<<<<<< main\n'
    'save(commit=True)\n'
    '||||||| base\n'
    'save()\n'
    '=======\n'
    'timeout = 60\n'
    'save()\n'
    '>>>>>>> branch\n'
    'line below\n'
)


def test_parse_diff3_and_applied_lines() -> None:
    doc = parse_conflicts(SMART)
    hunk, = doc.hunks
    assert doc.segments[0] == Plain(("line above\n",))
    assert hunk.main == ("save(commit=True)\n",)
    assert hunk.ancestor == ("save()\n",)
    assert hunk.branch == ("timeout = 60\n", "save()\n")
    assert render_resolution(doc, {}) == SMART
    with_applied = annotate_applied(doc, "save(commit=True)\nline below\n")
    assert with_applied.segments[0] == Applied(("line above\n",))
    assert with_applied.hunks == (hunk,)


def test_parse_plain_git_markers_and_unterminated_block() -> None:
    text = "<<<<<<<<< HEAD\r\nmain\r\n=========\r\nbranch\r\n>>>>>>>>> incoming"
    doc = parse_conflicts(text)
    assert doc.hunks[0].ancestor is None
    assert render_resolution(doc, {}) == text
    assert parse_conflicts("<<<<<<< HEAD\npartial").malformed
    assert parse_conflicts("partial\n>>>>>>> incoming\n").malformed


@pytest.mark.parametrize("choice, expected", [
    ("main", "save(commit=True)\n"),
    ("branch", "timeout = 60\nsave()\n"),
    ("main-first", "timeout = 60\nsave(commit=True)\n"),
    ("branch-first", "timeout = 60\nsave(commit=True)\n"),
    ("edited", "reviewed manually\n"),
])
def test_resolution_choices(choice: Choice, expected: str) -> None:
    doc = parse_conflicts(SMART)
    result = resolve_hunk(doc.hunks[0], choice, ("reviewed manually\n",))
    assert render_resolution(doc, {1: result}) == f"line above\n{expected}line below\n"


def test_conflicting_whole_lines_merge_in_selected_order() -> None:
    doc = parse_conflicts("<<<<<<< main\nA\n||||||| base\nB\n=======\nC\n>>>>>>> branch\n")
    assert resolve_hunk(doc.hunks[0], "main-first").lines == ("A\n", "C\n")
    assert resolve_hunk(doc.hunks[0], "branch-first").lines == ("C\n", "A\n")


async def start_conflict(demo: DemoRepo) -> ConflictSession:
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase"))
    state = await seq.advance()
    assert state.phase == "conflict"
    return ConflictSession(await Repository.open(state.worktree), state)


async def test_choice_stages_file_and_undo_survives_restart(isolated_demo: DemoRepo) -> None:
    session = await start_conflict(isolated_demo)
    path = Path("bot/polls.py")
    initial = await session.file(path)
    assert initial.unmerged and initial.unresolved_hunks == 1

    resolved = await session.take_hunk(path, 1, "branch")

    assert not resolved.unmerged
    assert resolved.unresolved_hunks == 0
    assert (session.repo.root / path).read_text().endswith("return 'What do you think?'\n")
    assert path not in (await session.repo.status()).unmerged
    saved = StateStore(session.repo).load_operation()
    assert saved is not None
    reopened = ConflictSession(session.repo, saved)

    previous = await reopened.undo(path)

    assert previous.unmerged and previous.unresolved_hunks == 1
    assert previous.record.current.index == initial.record.current.index
    assert previous.record.current.image == initial.record.current.image
    assert path in (await session.repo.status()).unmerged


async def test_whole_file_confirm_and_undo_preserve_external_edit(isolated_demo: DemoRepo) -> None:
    session = await start_conflict(isolated_demo)
    path = Path("bot/polls.py")
    await session.take_hunk(path, 1, "main")
    target = session.repo.root / path
    target.write_text("# manual edit\n")
    with pytest.raises(OperationError, match="manual edits"):
        await session.take_file(path, "branch")
    await session.take_file(path, "branch", overwrite=True)
    await session.undo(path)
    assert target.read_text() == "# manual edit\n"


async def test_stage_marker_free_manual_edits_only(isolated_demo: DemoRepo) -> None:
    session = await start_conflict(isolated_demo)
    (session.repo.root / "bot/polls.py").write_text("def prompt():\n    return 'manual resolution'\n")
    assert await stage_external_resolutions(session.repo) == (Path("tests/test_polls.py"),)
