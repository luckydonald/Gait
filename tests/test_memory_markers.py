"""Add the memory deletion markers of base repositories while Gait commits."""

import os
import sys
from functools import partial
from pathlib import Path
from subprocess import CalledProcessError

import pytest

from gait.cli import command, main
from gait.core.continuation import continue_operation
from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError
from gait.core.memory_markers import MARKER_SCRIPT, MemoryReview, check_message
from gait.core.operation import OperationError
from gait.core.sequencer import Sequencer
from gait.core.settings_sync import SettingsChoice, SettingsReview
from gait.core.state import CommitEdit, OperationKind
from tests.fixtures.demo_repo import DemoRepo, commit, git, write
from tests.fixtures.memory_repo import (
    CONFLICT, FEATURE, NOTE, NOTE_MARKER, OTHER, OTHER_MARKER, MemoryRepo, build_memory_repo, delete,
)
from tests.fixtures.settings_repo import CONFLICT as SETTINGS_CONFLICT
from tests.fixtures.settings_repo import FEATURE as SETTINGS_FEATURE
from tests.fixtures.settings_repo import build_settings_repo, forget
from tests.test_sequencer import plan_for


@pytest.fixture
def memory_repo(isolated_demo: DemoRepo) -> MemoryRepo:
    return build_memory_repo(isolated_demo)


async def start(
    memory: MemoryRepo, kind: OperationKind = "rebase", edit: CommitEdit | None = None,
) -> Sequencer:
    sequencer = Sequencer(await Repository.open(memory.main))
    plan = await plan_for(sequencer.repo, kind, FEATURE)
    await sequencer.start(plan, {plan.commits[0].sha: edit} if edit else None)
    return sequencer


@pytest.mark.parametrize("kind", ["rebase", "merge", "cherry-pick"])
async def test_replayed_deletion_gets_its_marker(memory_repo: MemoryRepo, kind: OperationKind) -> None:
    memory_repo.forget_note()
    memory_repo.install_hook()
    sequencer = await start(memory_repo, kind)

    state = await sequencer.advance()

    assert state.phase == "completed"
    assert list(state.memory_markers.values()) == [[NOTE_MARKER]]
    assert memory_repo.message().endswith(f"\n\n{NOTE_MARKER}")
    assert not git(memory_repo.main, memory_repo.demo.env, "status", "--porcelain")


async def test_marked_message_stays_unchanged(memory_repo: MemoryRepo) -> None:
    def marked(checkout: Path) -> None:
        delete(checkout, memory_repo.demo.env, NOTE)
        git(checkout, memory_repo.demo.env, "commit", "-m", "Forget the note", "-m", NOTE_MARKER)

    memory_repo.branch(marked)
    memory_repo.install_hook()
    git(memory_repo.main, memory_repo.demo.env, "branch", "-f", FEATURE, f"{FEATURE}~1")
    sequencer = await start(memory_repo)

    state = await sequencer.advance()

    assert state.phase == "completed" and not state.memory_markers
    assert memory_repo.message() == f"Forget the note\n\n{NOTE_MARKER}"


async def test_edited_message_keeps_its_edits(memory_repo: MemoryRepo) -> None:
    memory_repo.forget_note()
    memory_repo.install_hook()
    sequencer = await start(memory_repo, edit=CommitEdit(message="Reworded\n\nWith a body.\n"))

    await sequencer.advance()

    assert memory_repo.message() == f"Reworded\n\nWith a body.\n\n{NOTE_MARKER}"


async def stop_for_review(memory: MemoryRepo) -> Sequencer:
    """Delete a memory while resolving a conflict, which the original commit had not done."""
    memory.branch(lambda checkout: None, conflict=True)
    memory.install_hook()
    sequencer = await start(memory)
    state = await sequencer.advance()
    assert state.phase == "conflict"
    delete(state.worktree, memory.demo.env, OTHER)
    write(state.worktree, CONFLICT, "resolved\n")
    git(state.worktree, memory.demo.env, "add", "--", CONFLICT)
    with pytest.raises(MemoryReview, match=OTHER):
        await continue_operation(sequencer.repo)
    return sequencer


async def test_new_deletion_stops_until_confirmed(memory_repo: MemoryRepo) -> None:
    sequencer = await stop_for_review(memory_repo)
    state = sequencer.active_state()
    assert state.phase == "committing" and state.memory_review and OTHER in state.last_error
    assert git(state.worktree, memory_repo.demo.env, "rev-parse", "HEAD") == state.step_head
    with pytest.raises(MemoryReview) as review:
        await continue_operation(sequencer.repo)
    assert [item.marker for item in review.value.markers] == [OTHER_MARKER]
    assert f"-{OTHER}" in review.value.diff

    result = await continue_operation(sequencer.repo, confirm_memory=True)

    assert result.after.phase == "completed" and not result.after.memory_review
    assert memory_repo.message().endswith(f"\n\n{OTHER_MARKER}")


async def test_changed_deletions_are_reviewed_again(memory_repo: MemoryRepo) -> None:
    sequencer = await stop_for_review(memory_repo)
    first = sequencer.active_state().memory_review
    delete(sequencer.active_state().worktree, memory_repo.demo.env, NOTE)

    with pytest.raises(MemoryReview, match=NOTE):
        await continue_operation(sequencer.repo, confirm_memory=True)

    assert sequencer.active_state().memory_review != first
    assert (await continue_operation(sequencer.repo, confirm_memory=True)).after.phase == "completed"
    assert memory_repo.message().endswith(f"\n\n{NOTE_MARKER}\n{OTHER_MARKER}")


async def test_confirmation_survives_a_failed_commit(memory_repo: MemoryRepo) -> None:
    sequencer = await stop_for_review(memory_repo)
    hook = memory_repo.main / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\necho rejected >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    with pytest.raises(CommandError, match="rejected"):
        await continue_operation(sequencer.repo, confirm_memory=True)
    assert not sequencer.active_state().memory_markers
    hook.unlink()

    result = await continue_operation(sequencer.repo)

    assert result.after.phase == "completed" and result.after.memory_markers


async def test_shell_continue_shows_the_review_and_takes_the_confirmation(
    memory_repo: MemoryRepo, capsys: pytest.CaptureFixture[str],
) -> None:
    await stop_for_review(memory_repo)

    assert await command("continue", memory_repo.main, "never") == 1
    output = capsys.readouterr().err
    assert OTHER_MARKER in output and f"-{OTHER}" in output
    assert "gait continue --confirm-memory-deletion" in output

    assert await command("continue", memory_repo.main, "never", confirm_memory=True) == 0
    assert f"Added to the message: {OTHER_MARKER}." in capsys.readouterr().out


def test_confirmation_flag_is_rejected_elsewhere() -> None:
    with pytest.raises(SystemExit):
        main(["status", "--confirm-memory-deletion"])


def stop_git(memory: MemoryRepo, *args: str) -> None:
    """Leave a Git operation stopped on a resolved conflict."""
    with pytest.raises(CalledProcessError):
        git(memory.main, memory.demo.env, *args)
    write(memory.main, CONFLICT, "resolved\n")
    git(memory.main, memory.demo.env, "add", "--", CONFLICT)


@pytest.mark.parametrize("kind", ["merge", "cherry-pick"])
async def test_adopted_operation_gets_its_marker(memory_repo: MemoryRepo, kind: str) -> None:
    memory_repo.forget_note(conflict=True)
    stop_git(memory_repo, kind, FEATURE)
    memory_repo.install_hook()

    result = await continue_operation(await Repository.open(memory_repo.main))

    assert result.after.phase == "completed"
    assert list(result.after.memory_markers.values()) == [[NOTE_MARKER]]
    assert NOTE_MARKER in memory_repo.message().splitlines()


async def test_adopted_revert_asks_before_deleting(memory_repo: MemoryRepo) -> None:
    env = memory_repo.demo.env
    added = commit(memory_repo.main, env, "Add a memory", {"ai/memory/new.md": "new\n", CONFLICT: "added\n"})
    commit(memory_repo.main, env, "Move on", {CONFLICT: "moved\n"})
    stop_git(memory_repo, "revert", "--no-edit", added)
    memory_repo.install_hook()
    repo = await Repository.open(memory_repo.main)

    with pytest.raises(MemoryReview, match="new.md"):
        await continue_operation(repo)
    result = await continue_operation(repo, confirm_memory=True)

    assert result.after.phase == "completed"
    assert "Deleted Memory: new.md" in memory_repo.message().splitlines()


async def test_adopted_rebase_is_left_to_git(memory_repo: MemoryRepo) -> None:
    memory_repo.forget_note(conflict=True)
    git(memory_repo.main, memory_repo.demo.env, "switch", FEATURE)
    stop_git(memory_repo, "rebase", "deploy4")
    memory_repo.install_hook()

    result = await continue_operation(await Repository.open(memory_repo.main))

    assert result.after.phase == "completed" and not result.after.memory_markers


@pytest.mark.parametrize("choice", ["apply", "skip"])
async def test_settings_and_memory_reviews_of_one_step_both_finish(
    isolated_demo: DemoRepo, choice: SettingsChoice,
) -> None:
    settings = build_settings_repo(isolated_demo)
    memory = build_memory_repo_next_to_settings(isolated_demo)
    settings.branch(partial(forget, command="curl"), conflict=True)
    sequencer = Sequencer(await Repository.open(memory.main))
    await sequencer.start(await plan_for(sequencer.repo, "rebase", SETTINGS_FEATURE))
    state = await sequencer.advance()
    delete(state.worktree, isolated_demo.env, OTHER)
    write(state.worktree, SETTINGS_CONFLICT, "resolved\n")
    git(state.worktree, isolated_demo.env, "add", "--", SETTINGS_CONFLICT)
    with pytest.raises(SettingsReview):
        await continue_operation(sequencer.repo)
    with pytest.raises(MemoryReview):
        await continue_operation(sequencer.repo, choice)

    result = await continue_operation(sequencer.repo, confirm_memory=True)

    assert result.after.phase == "completed" and not result.after.settings_skipped
    assert settings.committed_commands("HEAD") == (["ls", "curl"] if choice == "apply" else ["ls"])
    assert OTHER_MARKER in memory.message().splitlines()


def build_memory_repo_next_to_settings(demo: DemoRepo) -> MemoryRepo:
    """Both fixtures write `shared.txt`, so the second one finds it committed already."""
    write(demo.main, CONFLICT, "memories\n")
    return build_memory_repo(demo)


async def test_skipped_sync_is_reviewed_again_after_a_failed_commit(isolated_demo: DemoRepo) -> None:
    settings = build_settings_repo(isolated_demo)
    settings.branch(partial(forget, command="curl"))
    settings.install_hook()
    sequencer = Sequencer(await Repository.open(settings.main))
    await sequencer.start(await plan_for(sequencer.repo, "rebase", SETTINGS_FEATURE))
    with pytest.raises(SettingsReview):
        await sequencer.advance()
    with pytest.raises(CommandError, match="out of sync"):
        await continue_operation(sequencer.repo, "skip")

    with pytest.raises(SettingsReview):
        await continue_operation(sequencer.repo)


async def stage_deletion(memory: MemoryRepo) -> Repository:
    delete(memory.main, memory.demo.env, NOTE)
    return await Repository.open(memory.main)


async def test_check_leaves_no_trace(memory_repo: MemoryRepo, capsys: pytest.CaptureFixture[str]) -> None:
    repo = await stage_deletion(memory_repo)
    modules = set(sys.modules)
    state = (os.getcwd(), sys.dont_write_bytecode)

    check = await check_message(repo, "Forget")

    assert not check.warning and check.result.markers == (NOTE_MARKER,)
    assert check.result.message == f"Forget\n\n{NOTE_MARKER}\n"
    assert not [name for name in set(sys.modules) - modules if name.startswith("gait_base_script")]
    assert not list(memory_repo.main.rglob("__pycache__"))
    assert (os.getcwd(), sys.dont_write_bytecode) == state
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("missing", ["deletion", "base/base", "script"])
async def test_check_only_runs_where_it_belongs(memory_repo: MemoryRepo, missing: str) -> None:
    repo = await stage_deletion(memory_repo)
    env = memory_repo.demo.env
    if missing == "deletion":
        git(repo.root, env, "restore", "--staged", "--", NOTE)
    elif missing == "base/base":
        git(repo.root, env, "update-ref", "-d", "refs/remotes/base/base")
    else:
        (repo.root / MARKER_SCRIPT).rename(repo.root / "moved.py")

    check = await check_message(repo, "Forget")

    assert check.result.message == "Forget" and not check.result.missing and not check.warning


API = "API_VERSION = 1\ndef check_message(root, message): "


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("def main(): return 0", "too old"),
        ("def (", "SyntaxError"),
        ("raise RuntimeError('boom')", "boom"),
        ("import sys\nsys.exit(3)", "SystemExit"),
        ("import missing_dependency", "ModuleNotFoundError"),
        ("API_VERSION = 99", "has 99"),
        ("API_VERSION = 1", "no check_message function"),
        ("API_VERSION = 1\ndef check_message(root): return {}", "TypeError"),
        (API + "raise KeyError('missing')", "KeyError"),
        (API + "return {}", "ValidationError"),
        (API + "return {'missing': [{'marker': 'x', 'paths': []}], 'message': 'y'}", "ValidationError"),
    ],
)
async def test_unusable_script_only_warns(memory_repo: MemoryRepo, script: str, expected: str) -> None:
    repo = await stage_deletion(memory_repo)
    (repo.root / MARKER_SCRIPT).write_text(script, encoding="utf-8")

    check = await check_message(repo, "Forget")

    assert expected in check.warning
    assert check.result.message == "Forget" and not check.result.missing
    assert not [name for name in sys.modules if name.startswith("gait_base_script")]


async def test_outdated_script_stays_quiet_without_deletions(memory_repo: MemoryRepo) -> None:
    (memory_repo.main / MARKER_SCRIPT).write_text("def main(): return 0", encoding="utf-8")

    check = await check_message(await Repository.open(memory_repo.main), "Nothing deleted")

    assert not check.warning


async def test_outdated_script_explains_the_failed_hook(memory_repo: MemoryRepo) -> None:
    """The destination has a script without the API, which still rejects the commit."""
    script = memory_repo.main / MARKER_SCRIPT
    outdated = script.read_text(encoding="utf-8").replace("API_VERSION = 1\n", "")
    memory_repo.forget_note()
    commit(memory_repo.main, memory_repo.demo.env, "Use the old script", {MARKER_SCRIPT.as_posix(): outdated})
    memory_repo.install_hook()
    sequencer = await start(memory_repo)

    with pytest.raises(OperationError, match="(?s)require explicit commit-message markers.*too old"):
        await sequencer.advance()
