"""Pilot flows for setup, progress, abort, and operation summaries."""

import asyncio
import subprocess
import sys
from html import unescape
from pathlib import Path

import pytest
from textual.pilot import Pilot

from gait.core.git.repo import Repository
from gait.core.sequencer import RunControl, Sequencer
from gait.core.state import OperationKind, OperationPhase, OperationState, StateStore
from gait.ui.app import GaitApp
from gait.ui.dialogs.cherry import CherryDialog
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.dialogs.picker import PickerDialog
from gait.ui.dialogs.resume import ResumeDialog
from gait.ui.screens.conflict import ConflictOverview
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.preview import OperationPreview
from gait.ui.screens.progress import Progress
from gait.ui.screens.result import OperationResult
from gait.ui.screens.setup import OperationSetup
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner
from tests.fixtures.demo_repo import DemoRepo, commit, git
from tests.test_navigation import stable_ui as stable_ui
from tests.test_sequencer import plan_for, stage_poll_resolution
from tests.test_skeleton import SnapCompare


async def wait_for_phase(app: GaitApp, pilot: Pilot[None], phase: OperationPhase) -> OperationState:
    async with asyncio.timeout(8):
        while app.operation is None or app.operation.phase != phase:
            await pilot.pause(0.05)
    return app.operation


async def test_setup_preview_stops_on_real_conflicts_and_aborts(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, Dashboard)
        await pilot.press("r")
        assert isinstance(app.screen, OperationSetup)
        assert app.screen.plan and len(app.screen.plan.commits) == 4
        await pilot.press("up", "up")
        assert "⏎) change branch" in app.screen.query_one(KeyFooter).render().plain
        await pilot.press("enter")
        assert isinstance(app.screen, PickerDialog)
        await pilot.press("escape", "down", "enter")
        assert isinstance(app.screen, PickerDialog)
        await pilot.press("escape", "tab")
        assert isinstance(app.screen, OperationSetup) and app.screen.kind == "merge"
        await pilot.press("tab", "s")
        assert isinstance(app.screen, OperationPreview)
        await pilot.press("s")
        assert isinstance(app.screen, (Progress, ConflictOverview))
        state = await wait_for_phase(app, pilot, "conflict")
        assert state.index == 2
        await pilot.press("A")
        assert isinstance(app.screen, ConfirmDialog)
        await pilot.press("left", "enter")
        async with asyncio.timeout(8):
            while not isinstance(app.screen, OperationResult):
                await pilot.pause(0.05)
        assert app.screen.aborted
        assert app.operation is None
        await pilot.press("escape")
        async with asyncio.timeout(8):
            while type(app.screen) is not Dashboard:
                await pilot.pause(0.05)
    assert git(stable_ui.feature, stable_ui.env, "rev-parse", "HEAD") == stable_ui.branch_tip


@pytest.fixture
def long_branch_demo(stable_ui: DemoRepo) -> DemoRepo:
    git(
        stable_ui.feature, stable_ui.env, "branch", "-m",
        "feature/the-very-long-branch-name-for-a-poll-reminder-with-timezones-and-retries",
    )
    return stable_ui


async def wait_for_rendered_text(app: GaitApp, pilot: Pilot[None], *expected: str) -> None:
    async with asyncio.timeout(3):
        while True:
            await pilot.pause(0.02)
            screen = unescape(app.export_screenshot(simplify=True)).replace("\xa0", " ")
            if all(text in screen for text in expected):
                return


@pytest.mark.parametrize("size", [(60, 20), (100, 12)])
async def test_setup_keeps_selected_row_and_warning_visible(long_branch_demo: DemoRepo, size: tuple[int, int]) -> None:
    app = GaitApp(long_branch_demo.main)
    async with app.run_test(size=size) as pilot:
        await pilot.press("r")
        await pilot.pause()
        setup = app.screen
        assert isinstance(setup, OperationSetup)
        assert setup.saved.selection == "start"
        await wait_for_rendered_text(app, pilot, "➤ Start rebase")

        await pilot.press("up", "up")
        assert setup.saved.selection == "source"
        await wait_for_rendered_text(app, pilot, "Branch to merge")
        assert setup.listing.scroll_offset.y == 0

        await pilot.press("down", "down")
        assert setup.saved.selection == "start"
        await wait_for_rendered_text(app, pilot, "➤ Start rebase")

        source = setup.source
        await setup.set_source(setup.destination)
        assert setup.plan is None
        await wait_for_rendered_text(app, pilot, "➤ Start rebase", "Choose different source")

        await setup.set_source(source)
        assert setup.plan is not None
        await wait_for_rendered_text(app, pilot, "➤ Start rebase")


async def test_setup_keeps_start_visible_after_resize(long_branch_demo: DemoRepo) -> None:
    app = GaitApp(long_branch_demo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("r")
        await pilot.pause()
        setup = app.screen
        assert isinstance(setup, OperationSetup)
        await wait_for_rendered_text(app, pilot, "➤ Start rebase")
        assert setup.listing.scroll_offset.y == 0

        await pilot.resize_terminal(100, 12)
        assert setup.saved.selection == "start"
        await wait_for_rendered_text(app, pilot, "➤ Start rebase")
        assert setup.listing.scroll_offset.y > 0


async def test_restart_opens_paused_progress_and_can_leave_for_continue(stable_ui: DemoRepo) -> None:
    repo = await Repository.open(stable_ui.main)
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase"))
    paused = await seq.advance(RunControl(True))
    assert paused.phase == "paused"

    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("c")
        assert isinstance(app.screen, Progress)
        assert "␣) resume" in app.screen.query_one(KeyFooter).render().plain
        await pilot.press("C")
        async with asyncio.timeout(8):
            while app.exit_output is None:
                await asyncio.sleep(0.05)
    assert "gait continue" in app.exit_message
    saved = seq.store.load_operation()
    assert saved and saved.phase == paused.phase and saved.index == paused.index
    assert saved.paused_at and seq.store.message_path.is_file()
    assert str(seq.store.handoff_path) in app.exit_message
    handoff = seq.store.handoff_path.read_text(encoding="utf-8")
    assert handoff.startswith("# Gait continuation\n")
    assert f"Operation worktree: {paused.worktree}" in handoff
    assert "## Unresolved files" not in handoff


async def test_conflict_mode_is_shared_and_persisted(stable_ui: DemoRepo) -> None:
    repo = await Repository.open(stable_ui.main)
    store = StateStore(repo)
    store.ui_path.parent.mkdir(parents=True, exist_ok=True)
    store.ui_path.write_text('{"version": 1}', encoding="utf-8")

    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("r")
        assert isinstance(app.screen, OperationSetup)
        assert app.screen.plan and app.screen.plan.mode == "direct"
        await pilot.press("right", "escape")
        assert store.load_ui().conflict_mode == "continue"

    reopened = GaitApp(stable_ui.main)
    async with reopened.run_test(size=(100, 30)) as pilot:
        await pilot.press("r")
        setup = reopened.screen
        assert isinstance(setup, OperationSetup)
        assert setup.plan and setup.plan.mode == "continue"
        await pilot.press("escape")
        dashboard = reopened.screen
        assert isinstance(dashboard, Dashboard)
        commits = await repo.log(setup.source.ref, 1)
        await reopened.choose_cherry(dashboard, setup.source, tuple(commits), cross_repo=False)
        await pilot.pause()
        assert isinstance(reopened.screen, CherryDialog)
        assert "On conflicts  ( ) direct editor  (•) continue mode" in reopened.screen.listing.rows[-2].label.plain
        await pilot.press("left", "escape")
        assert store.load_ui().conflict_mode == "direct"


async def test_abort_cli_restores_saved_operation(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase"))
    assert (await seq.advance(RunControl(True))).phase == "paused"
    seq.store.handoff_path.write_text("# Gait continuation\n", encoding="utf-8")
    executable = Path(sys.executable).with_name("gait")

    result = subprocess.run([executable, "abort"], cwd=demo.main, text=True, capture_output=True)

    assert result.returncode == 0
    assert result.stdout.startswith("gait: rebase aborted. feature/polls restored from bak/")
    assert seq.store.load_operation() is None
    assert not seq.store.handoff_path.exists()
    assert await repo.resolve("feature/polls") == demo.branch_tip
    assert await repo.resolve("deploy4") == demo.main_tip


async def test_abort_cli_adopted_git_merge(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.feature)
    await repo.git.run("merge", "deploy4", check=False)
    executable = Path(sys.executable).with_name("gait")
    result = subprocess.run([executable, "abort"], cwd=isolated_demo.main, text=True, capture_output=True)
    assert result.returncode == 0
    assert result.stdout == "gait: merge aborted. Git restored DTB-polls.\n"
    assert not (await repo.status()).dirty


async def prepare_destination_move(demo: DemoRepo) -> OperationState:
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase"))
    conflict = await seq.advance()
    assert conflict.phase == "conflict"
    commit(demo.main, demo.env, "Destination update", {"destination.txt": "New work\n"})
    await stage_poll_resolution(seq, conflict)
    return conflict


async def wait_for_destination_dialog(app: GaitApp, pilot: Pilot[None]) -> None:
    async with asyncio.timeout(8):
        while not isinstance(app.screen, ConfirmDialog):
            await pilot.pause(0.05)
    assert app.screen.heading == "Destination moved" and app.screen.action_text == "Replay"


async def test_destination_move_dialog_can_cancel_retry_and_replay(stable_ui: DemoRepo) -> None:
    conflict = await prepare_destination_move(stable_ui)
    app = GaitApp(stable_ui.main, resume_prompt=True)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, ResumeDialog)
        await pilot.press("down", "enter")
        await wait_for_destination_dialog(app, pilot)
        await pilot.press("enter")
        assert isinstance(app.screen, Progress)
        previous = app.screen
        banner = previous.query_one(ReasonBanner)
        assert banner.display and "c) retry" in str(banner.content)
        assert previous.operation.phase == "finishing"
        assert await app.view.repo.resolve("feature/polls") == stable_ui.branch_tip

        await pilot.press("c")
        await wait_for_destination_dialog(app, pilot)
        await pilot.press("left", "enter")
        final = await wait_for_phase(app, pilot, "completed")
        async with asyncio.timeout(8):
            while not isinstance(app.screen, OperationResult):
                await pilot.pause(0.05)
        assert previous not in app.screen_stack
        assert final.commits != conflict.commits and final.destination_moved
        assert await app.view.repo.resolve("deploy4") == final.result_head
        assert (stable_ui.main / "bot/polls.py").read_text() == "RESOLVED = True\n"


def test_destination_move_dialog_snapshot(stable_ui: DemoRepo, snap_compare: SnapCompare) -> None:
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.pause()
        state = await prepare_destination_move(stable_ui)
        app.operation = state
        await app.show_resume_prompt(state)
        await pilot.press("down", "enter")
        await wait_for_destination_dialog(app, pilot)

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)


def test_result_reports_destination_that_already_contains_replay(tmp_path: Path) -> None:
    state = OperationState(
        worktree=tmp_path, kind="rebase", branch="feature/polls", destination="deploy4",
        phase="completed", result_head="abc123456789",
    )
    summary = OperationResult(state, "").summary().plain
    assert "deploy4 already contains abc1234" in summary
    assert "fast-forwarded" not in summary


@pytest.mark.parametrize(
    "screen_id",
    [
        "S03", "S03-branch", "S03-main", "S03-merge", "S05a", "S05a-merge",
        "S05", "S05-paused", "S05-merge", "S26", "S26-failure", "S28",
    ],
)
def test_operation_snapshot(screen_id: str, stable_ui: DemoRepo, snap_compare: SnapCompare) -> None:
    demo = stable_ui
    app = GaitApp(demo.main)
    kind: OperationKind = "merge" if screen_id.endswith("-merge") else "rebase"

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.pause()
        repo = app.view.repo
        if screen_id in {"S05", "S05-paused", "S05-merge", "S26", "S26-failure", "S28"}:
            source = "feature/polls"
            if screen_id == "S26":
                await repo.git.run("branch", "feature/clean", "feature/polls~3")
                source = "feature/clean"
            plan = await plan_for(repo, kind, source)
            seq = Sequencer(repo)
            state = await seq.start(plan)
            app.operation = state
            if screen_id == "S26":
                app.operation = await seq.advance()
                app.show_operation_result(app.operation, "")
            elif screen_id == "S26-failure":
                from gait.core.abort import AbortReport

                stopped = await seq.abort()
                app.operation = None
                app.show_operation_result(None, AbortReport.from_state(stopped).message, aborted=True)
            elif screen_id == "S28":
                app.confirm_abort(app.abort_confirmed)
            else:
                if screen_id == "S05-paused":
                    state = await seq.advance(RunControl(True))
                elif screen_id == "S05":
                    state = (await seq.advance(RunControl(True))).model_copy(update={"phase": "ready"})
                app.operation = state
                app.push_screen(Progress(state, plan.commits, auto_run=False))
            await pilot.pause()
            return
        await pilot.press("m" if kind == "merge" else "r")
        if screen_id == "S03-branch":
            await pilot.press("up", "up", "enter")
        elif screen_id == "S03-main":
            await pilot.press("up", "enter")
        elif screen_id.startswith("S05a"):
            await pilot.press("enter")
        await pilot.pause(0.2)

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)
