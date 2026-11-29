"""Fetch overlay, fetched commits and pull strategy walkthroughs."""

import pytest
from textual.pilot import Pilot

from gait.ui.app import GaitApp
from gait.ui.screens.conflict import ConflictOverview
from gait.ui.screens.fetch import FetchChanges, FetchOutput, FetchScreen
from gait.ui.screens.history import CommitFiles, CommitList, CommitReview
from gait.ui.screens.pull import PullScreen
from gait.ui.widgets.chrome import ReasonBanner
from tests.fixtures.demo_repo import DemoRepo
from tests.test_conflict_ui import wait_for_overview
from tests.test_fetch_pull import local_upstream
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare


async def open_fetch(app: GaitApp, pilot: Pilot[None]) -> FetchScreen:
    await pilot.press("f")
    screen = current_screen(app)
    assert isinstance(screen, FetchScreen)
    for _ in range(40):
        if not screen.fetching:
            break
        await pilot.pause(0.05)
    assert not screen.fetching and len(screen.reports) == 2
    return screen


async def open_pull(app: GaitApp, pilot: Pilot[None]) -> PullScreen:
    await pilot.press("p")
    for _ in range(40):
        screen = current_screen(app)
        if isinstance(screen, PullScreen):
            return screen
        await pilot.pause(0.05)
    raise AssertionError("Pull preview did not open")


async def test_fetch_commit_chain_and_fast_forward_reason(stable_ui: DemoRepo) -> None:
    local_upstream(stable_ui, failed_remote=True)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_fetch(app, pilot)
        await pilot.press("enter", "enter")
        commits = current_screen(app)
        assert isinstance(commits, CommitList)
        assert [item.subject for item in commits.commits] == ["Document feeds", "Change poll text upstream", "Add feed parser"]
        await pilot.press("enter")
        assert isinstance(current_screen(app), CommitReview)
        await pilot.press("enter")
        assert isinstance(current_screen(app), CommitFiles)
        await pilot.press("escape", "escape", "escape", "escape")
        screen = await open_pull(app, pilot)
        assert screen.preview.divergence
        await pilot.press("end", "enter")
        assert current_screen(app) is screen
        assert screen.query_one(ReasonBanner).display
        assert "Fast-forward only is not possible" in str(screen.query_one(ReasonBanner).content)


async def test_fetch_pull_can_open_the_conflict_resolver(stable_ui: DemoRepo) -> None:
    local_upstream(stable_ui, failed_remote=True)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_fetch(app, pilot)
        await open_pull(app, pilot)
        await pilot.press("home", "enter")
        await wait_for_overview(app, pilot)
        screen = current_screen(app)
        assert isinstance(screen, ConflictOverview)
        assert screen.session.roles.main == "origin/deploy4"
        assert screen.session.roles.branch == "deploy4"


@pytest.mark.parametrize("screen_id", ["S23", "S23-error", "S23a", "S24"])
def test_fetch_pull_snapshot(screen_id: str, stable_ui: DemoRepo, snap_compare: SnapCompare) -> None:
    local_upstream(stable_ui, failed_remote=True)
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        await open_fetch(app, pilot)
        if screen_id == "S23-error":
            await pilot.press("down", "enter")
            assert isinstance(current_screen(app), FetchOutput)
        elif screen_id == "S23a":
            await pilot.press("enter")
            assert isinstance(current_screen(app), FetchChanges)
        elif screen_id == "S24":
            await open_pull(app, pilot)

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)
