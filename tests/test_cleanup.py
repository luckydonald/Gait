"""S25 confirmations and cleanup on disposable worktrees."""

import asyncio
import subprocess
import sys
from pathlib import Path

import pytest
from rich.text import Text
from textual.pilot import Pilot
from textual.widgets import Static

from gait.core.cleanup import Cleanup, CleanupAction, prepare_cleanup
from gait.core.continuation import continue_operation
from gait.core.editing.excerpt import Scratch
from gait.core.git.repo import Repository
from gait.core.git.runner import CommandResult
from gait.core.operation import OperationError
from gait.core.paseo import Paseo, PaseoOverview, Workspace
from gait.core.state import StateStore, UiState
from gait.ui.app import GaitApp
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.screens.cleanup import CleanupScreen
from gait.ui.theme import OPERATION, SPINNER
from tests.fixtures.demo_repo import DemoRepo
from tests.test_conflict_core import start_conflict
from tests.test_continue import resolve_files
from tests.test_navigation import current_screen, install_mock_paseo
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare


async def complete(demo: DemoRepo) -> Repository:
    await start_conflict(demo)
    resolve_files(demo.feature)
    repo = await Repository.open(demo.main)
    result = await continue_operation(repo)
    assert result.after.phase == "completed"
    return repo


async def test_cleanup_preserves_backup_ui_and_skipped_paths(isolated_demo: DemoRepo, request: pytest.FixtureRequest) -> None:
    demo = isolated_demo
    repo = await complete(demo)
    store = StateStore(repo)
    state = store.load_operation()
    assert state and state.backup
    store.save_ui(UiState())
    scratch = Scratch.create("pending.py", (store.editor_directory,), operation_id=state.operation_id)
    unrelated = Scratch.create("another.py", (store.editor_directory,), operation_id="different-operation")
    request.addfinalizer(scratch.close)
    request.addfinalizer(unrelated.close)
    cleanup = await prepare_cleanup(repo, "feature/polls")
    (demo.feature / "do-not-delete.txt").write_text("unsaved work", encoding="utf-8")
    assert await cleanup.dirty_paths() == (Path("do-not-delete.txt"),)
    with pytest.raises(OperationError, match="Confirm"):
        await cleanup.perform("remove worktree")
    with pytest.raises(OperationError, match="checkout"):
        await cleanup.perform("delete branch")
    assert demo.feature.is_dir() and store.operation_path.is_file()
    assert await cleanup.perform("remove worktree", force=True)
    assert await cleanup.perform("delete branch")
    assert await cleanup.perform("remove state")
    assert not demo.feature.exists()
    assert "feature/polls" not in {branch.name for branch in await repo.branches()}
    assert store.ui_path.is_file() and not store.operation_path.exists()
    assert not scratch.directory.exists() and not scratch.links[0].exists()
    assert unrelated.directory.is_dir() and unrelated.links[0].is_symlink()
    assert await repo.resolve(state.backup) == demo.branch_tip


async def test_cleanup_rejects_unmerged_branch(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    with pytest.raises(OperationError, match="commits outside"):
        await prepare_cleanup(repo, "feature/polls")


async def test_cleanup_cli_skips_and_confirms_individual_steps(stable_ui: DemoRepo) -> None:
    repo = await complete(stable_ui)
    executable = Path(sys.executable).with_name("gait")
    run = subprocess.run(
        [executable, "cleanup", "feature/polls", "--color=never"],
        cwd=repo.root, text=True, input="n\nn\ny\n", capture_output=True,
    )
    assert run.returncode == 0, run.stderr
    assert "Remove Git worktree" in run.stdout and "Delete branch feature/polls" in run.stdout
    assert stable_ui.feature.exists() and await repo.resolve("refs/heads/feature/polls")
    assert StateStore(repo).load_operation() is None


async def test_dirty_cleanup_dialog_can_cancel(stable_ui: DemoRepo) -> None:
    await complete(stable_ui)
    (stable_ui.feature / "unsaved").write_text("don't delete", encoding="utf-8")
    app = GaitApp(stable_ui.main, cleanup_branch="feature/polls")
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert isinstance(current_screen(app), CleanupScreen)
        await pilot.press("y")
        assert isinstance(current_screen(app), ConfirmDialog)
        await pilot.press("enter")
        assert stable_ui.feature.exists()
        await pilot.press("y", "left", "enter")
        assert not stable_ui.feature.exists()
        await pilot.press("y", "y")
        assert app.store and app.store.load_operation() is None


async def test_cleanup_highlights_the_running_step(stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    await complete(stable_ui)
    started = asyncio.Event()
    release = asyncio.Event()
    perform = Cleanup.perform

    async def slow_perform(self: Cleanup, action: CleanupAction, *, force: bool = False) -> bool:
        started.set()
        await release.wait()
        return await perform(self, action, force=force)

    monkeypatch.setattr(Cleanup, "perform", slow_perform)
    app = GaitApp(stable_ui.main, cleanup_branch="feature/polls")
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        screen = current_screen(app)
        assert isinstance(screen, CleanupScreen)
        await pilot.press("y")
        await asyncio.wait_for(started.wait(), timeout=2)
        try:
            content = screen.query_one("#cleanup-steps", Static).content
            assert isinstance(content, Text)
            assert f"{SPINNER} 2/4  Remove Git worktree" in content.plain
            assert any(span.style == f"bold {OPERATION}" for span in content.spans)
            await pilot.press("n", "escape", "y")
            assert screen.index == 1
        finally:
            release.set()
        async with asyncio.timeout(5):
            while screen.running:
                await pilot.pause(0.05)
        assert screen.completed[1] == "done"


async def test_auto_cleanup_waits_for_dirty_confirmation(stable_ui: DemoRepo) -> None:
    repo = await complete(stable_ui)
    (stable_ui.feature / "unsaved").touch()
    app = GaitApp(stable_ui.main, cleanup_branch="feature/polls")
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        screen = current_screen(app)
        assert isinstance(screen, CleanupScreen)
        await pilot.press("a")
        assert isinstance(current_screen(app), ConfirmDialog)
        await pilot.press("enter")
        assert screen.completed == ["skipped", "", "", ""]
        assert StateStore(repo).operation_path.exists()
        assert stable_ui.feature.exists()
        await pilot.press("a", "left", "enter")
        async with asyncio.timeout(5):
            while screen.running:
                await pilot.pause(0.05)
        assert screen.completed == ["skipped", "done", "done", "done"]
        assert not stable_ui.feature.exists()
        assert "feature/polls" not in {branch.name for branch in await repo.branches()}
        assert not StateStore(repo).operation_path.exists()


def test_cleanup_snapshot(stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch, snap_compare: SnapCompare) -> None:
    install_mock_paseo(stable_ui, monkeypatch)
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.pause()
        await complete(stable_ui)
        screen = current_screen(app)
        from gait.ui.screens.base import GaitScreen

        assert isinstance(screen, GaitScreen)
        await app.show_cleanup(screen, "feature/polls")
        assert isinstance(current_screen(app), CleanupScreen)

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)


async def test_archive_uses_matching_workspace_id(isolated_demo: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = await complete(isolated_demo)
    workspace = Workspace.model_validate({
        "workspaceId": "workspace-source", "cwd": isolated_demo.feature, "name": "polls", "isolation": "worktree",
    })
    other = Workspace.model_validate({"workspaceId": "other", "cwd": isolated_demo.main, "name": "main"})
    paseo = Paseo("paseo", repo.root)
    calls: list[tuple[str, ...]] = []

    async def request(self: Paseo, *args: str, check: bool = True) -> CommandResult:
        calls.append(args)
        return CommandResult(args, 0, b"", b"")

    monkeypatch.setattr(Paseo, "run", request)
    cleanup = await prepare_cleanup(repo, "feature/polls", paseo, PaseoOverview((other, workspace), ()))
    (isolated_demo.feature / "unsaved").touch()
    with pytest.raises(OperationError, match="Confirm"):
        await cleanup.perform("archive")
    assert not calls
    assert await cleanup.perform("archive", force=True)
    assert calls == [("workspace", "archive", workspace.id)]
