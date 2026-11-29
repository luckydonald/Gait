"""Conflict walkthroughs, live Git adoption and 100×30 snapshots."""

import asyncio
from pathlib import Path

import pytest
from textual.pilot import Pilot

from gait.core.adopt import adopt_operation
from gait.core.conflicts.session import ConflictSession
from gait.core.git.repo import Repository
from gait.core.sequencer import Sequencer
from gait.ui.app import GaitApp
from gait.ui.dialogs.hunks import BoundaryDialog, HunkPicker
from gait.ui.screens.browser import FileBrowser, build_tree_rows
from gait.ui.screens.conflict import ConflictOverview
from gait.ui.screens.cleanup import CleanupScreen
from gait.ui.screens.hunks import HunkView
from gait.ui.screens.result import OperationResult
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner
from tests.fixtures.demo_repo import DemoRepo
from tests.test_conflict_core import start_conflict
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_sequencer import plan_for
from tests.test_skeleton import SnapCompare

BOT = Path("bot/polls.py")
TESTS = Path("tests/test_polls.py")


def test_collapses_single_entry_directories() -> None:
    rows = build_tree_rows(
        [Path("bot/polls.py"), Path("bot/settings.py"), Path("migrations/0003/poll_timeout.sql")],
        Path(),
    )
    assert [(row.label, row.directory) for row in rows] == [
        ("bot/", True), ("migrations/0003/poll_timeout.sql", False),
    ]


async def wait_for_overview(app: GaitApp, pilot: Pilot[None]) -> ConflictOverview:
    async with asyncio.timeout(10):
        while type(app.screen) is not ConflictOverview:
            await pilot.pause(0.05)
    screen = app.screen
    assert isinstance(screen, ConflictOverview)
    return screen


async def test_full_conflict_keyboard_flow(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("r", "s", "s")
        overview = await wait_for_overview(app, pilot)
        await pilot.press("n")
        assert "2 unresolved files" in str(overview.query_one(ReasonBanner).content)
        await pilot.press("enter")
        browser = app.screen
        assert isinstance(browser, FileBrowser)
        assert browser.mode == "conflicts"
        await pilot.press("enter")
        view = app.screen
        assert isinstance(view, HunkView)
        assert view.file.path == BOT
        await pilot.press("enter")
        assert isinstance(app.screen, HunkPicker)
        await pilot.press("4")
        assert view.is_resolved
        assert "change resolved hunk" in view.query_one(KeyFooter).render().plain
        await pilot.press("u")
        assert not view.is_resolved
        await pilot.press("1", "f7")
        boundary = app.screen
        assert isinstance(boundary, BoundaryDialog)
        assert boundary.heading == "Go to next file?"
        await pilot.press("f7")
        assert view.file.path == TESTS
        await pilot.press("f7")
        blocked = app.screen
        assert isinstance(blocked, BoundaryDialog)
        assert blocked.heading == "Unresolved hunks"
        await pilot.press("escape", "2", "down")
        finish = app.screen
        assert isinstance(finish, BoundaryDialog)
        assert finish.heading == "Finish resolving?"
        await pilot.press("enter")
        assert await wait_for_overview(app, pilot) is overview
        async with asyncio.timeout(8):
            while not overview.can_continue:
                await pilot.pause(0.05)
        await pilot.press("n")
        async with asyncio.timeout(10):
            while not isinstance(current_screen(app), OperationResult):
                await pilot.pause(0.05)
        result = current_screen(app)
        assert isinstance(result, OperationResult)
        assert result.operation and result.operation.phase == "completed"
        await pilot.press("enter")
        assert isinstance(current_screen(app), CleanupScreen)


async def test_adopted_rebase_keeps_native_git_continuation(stable_ui: DemoRepo) -> None:
    feature = await Repository.open(stable_ui.feature)
    assert (await feature.git.run("rebase", "deploy4", check=False)).returncode
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("c")
        overview = await wait_for_overview(app, pilot)
        assert overview.session.state.adopted
        assert overview.session.roles.branch == "feature/polls"
        for path in await overview.session.known_paths():
            await overview.session.take_file(path, "branch" if path == BOT else "main")
        await pilot.press("n")
        async with asyncio.timeout(10):
            while app.operation is None or app.operation.phase != "completed":
                await pilot.pause(0.05)
    assert (await feature.status()).branch == "feature/polls"
    assert not (await feature.status()).dirty


async def test_browser_cycles_through_applicable_worktree_modes(stable_ui: DemoRepo) -> None:
    session = await start_conflict(stable_ui)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("c", "enter")
        screen = current_screen(app)
        assert isinstance(screen, FileBrowser)
        assert screen.mode == "conflicts"
        for mode in ("diff", "staged", "unstaged", "main checkout", "worktree", "conflicts"):
            await pilot.press("tab")
            assert screen.mode == mode
        assert screen.session and screen.session.repo.root == session.repo.root


async def session_for(demo: DemoRepo, screen_id: str) -> ConflictSession:
    if "-adopted" in screen_id:
        feature = await Repository.open(demo.feature)
        await feature.git.run("rebase", "deploy4", check=False)
        state = await adopt_operation(await Repository.open(demo.main), demo.feature)
        return ConflictSession(feature, state)
    if "-merge" in screen_id:
        repo = await Repository.open(demo.main)
        seq = Sequencer(repo)
        await seq.start(await plan_for(repo, "merge"))
        state = await seq.advance()
        assert state.phase == "conflict"
        return ConflictSession(repo, state)
    return await start_conflict(demo)


@pytest.mark.parametrize(
    "screen_id",
    [
        "S06", "S06-merge", "S06-adopted", "S06-blocked", "S06-merge-blocked", "S06-adopted-blocked", "S06-resolved",
        "S07", "S08", "S08-resolved", "S08-tree", "S09", "S09a", "S09-second", "S09a-second", "S09-tests", "S09a-tests",
        "S10", "S10-main", "S10-branch", "S10-main-first", "S10-second", "S10-tests",
        "S10-next-file", "S10-prev-file", "S10-finish", "S10-open", "S11", "S16",
    ],
)
def test_conflict_snapshot(screen_id: str, stable_ui: DemoRepo, snap_compare: SnapCompare) -> None:
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.pause()
        session = await session_for(stable_ui, screen_id)
        if "-second" in screen_id:
            target = session.repo.root / BOT
            with target.open("a") as file:
                file.write("\n<<<<<<< main\nLEVEL = 1\n||||||| base\nLEVEL = 0\n=======\nLEVEL = 2\n>>>>>>> branch\n")
        if screen_id.endswith("resolved") or screen_id == "S10-finish":
            for path in await session.known_paths():
                await session.take_file(path, "main")
        app.operation = session.state
        await app.open_conflict(session.state)
        await pilot.pause()
        assert isinstance(app.screen, ConflictOverview)

        if screen_id.startswith("S06"):
            if screen_id.endswith("blocked"):
                await pilot.press("n")
            return
        if screen_id == "S07":
            await pilot.press("o")
            return
        if screen_id in {"S08", "S08-resolved", "S08-tree", "S16"}:
            if screen_id in {"S08-tree", "S16"}:
                browser_state = app.ui_state.screen("S08")
                browser_state.browser_mode = "main checkout"
                browser_state.directory = "bot"
                if screen_id == "S16":
                    browser_state.selection = "bot/start.py"
            elif screen_id == "S08-resolved":
                app.ui_state.screen("S08").browser_mode = "diff"
            await pilot.press("enter")
            assert isinstance(app.screen, FileBrowser)
            if screen_id == "S16":
                await pilot.press("enter")
            return
        path = TESTS if screen_id.endswith("-tests") or screen_id in {"S10-prev-file", "S10-finish", "S10-open"} else BOT
        app.push_screen(HunkView(session, await session.file(path)))
        await pilot.pause()
        if screen_id.endswith("-second"):
            await pilot.press("f7")
        if screen_id.startswith("S09a"):
            await pilot.press("enter")
        elif screen_id == "S11":
            await pilot.press("A")
        elif screen_id == "S10-prev-file":
            await pilot.press("shift+f7")
        elif screen_id in {"S10-next-file", "S10-finish", "S10-open"}:
            await pilot.press("f7")
        elif screen_id.startswith("S10"):
            key = {"S10-main": "1", "S10-branch": "2", "S10-main-first": "3"}.get(screen_id, "4")
            await pilot.press(key)

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)
