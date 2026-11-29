"""Fetch overlay, fetched commits and pull strategy walkthroughs."""

import pytest
from textual.pilot import Pilot

from gait.ui.app import GaitApp
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.screens.conflict import ConflictOverview
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.fetch import FetchChanges, FetchOutput, FetchScreen
from gait.ui.screens.history import CommitFiles, CommitList, CommitReview
from gait.ui.screens.pull import PullScreen
from gait.ui.screens.result import OperationResult
from gait.ui.screens.setup import OperationSetup
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner
from tests.fixtures.demo_repo import DemoRepo, git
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


async def test_dashboard_prioritizes_main_upstream_and_opens_reconciliation(stable_ui: DemoRepo) -> None:
    fixture = local_upstream(stable_ui, failed_remote=True)
    app = GaitApp(stable_ui.feature)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_fetch(app, pilot)
        await pilot.press("escape", "home")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        assert dashboard.listing.selected and dashboard.listing.selected.key == "refs/remotes/origin/deploy4"
        assert len([row for row in dashboard.listing.rows if row.key == "refs/remotes/origin/deploy4"]) == 1
        await pilot.press("right")
        assert dashboard.focus_level == 2
        assert dashboard.visible_levels == (2, 3)
        assert dashboard.listing.selected and dashboard.listing.selected.key == fixture.incoming
        await pilot.press("left", "enter")
        screen = current_screen(app)
        assert isinstance(screen, PullScreen) and screen.reconcile
        assert screen.preview.local.name == "deploy4"
        assert [row.key for row in screen.listing.rows] == ["rebase", "force-push", "reverse-rebase", "merge", "ff-only"]
        await pilot.press("down", "enter", "enter")
        assert current_screen(app) is screen
        assert git(fixture.remote, stable_ui.env, "rev-parse", "deploy4") == fixture.incoming
        await pilot.press("enter", "left", "enter")
        assert isinstance(current_screen(app), OperationResult)
        assert git(fixture.remote, stable_ui.env, "rev-parse", "deploy4") == screen.preview.local.sha
        await pilot.press("escape")
        assert app.view.incoming_main is None


async def test_fetched_commits_keep_their_list_in_split_view(stable_ui: DemoRepo) -> None:
    local_upstream(stable_ui, failed_remote=True)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_fetch(app, pilot)
        await pilot.press("enter", "enter", "down")
        history = current_screen(app)
        assert isinstance(history, CommitList)
        selection = history.saved.selection
        fetched = [commit.sha for commit in history.commits]
        await pilot.press("right", "f11")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        assert dashboard.focus_level == 3
        assert [commit.sha for commit in dashboard.commits] == fetched
        assert dashboard.selected_commit and dashboard.selected_commit.sha == selection
        await pilot.press("left", "enter")
        history = current_screen(app)
        assert isinstance(history, CommitList)
        assert [commit.sha for commit in history.commits] == fetched
        assert history.saved.selection == selection


@pytest.mark.parametrize("diverged", [False, True])
async def test_remote_dashboard_shortcuts_target_the_selected_remote(stable_ui: DemoRepo, diverged: bool) -> None:
    fixture = local_upstream(stable_ui, diverged=diverged, failed_remote=True)
    app = GaitApp(stable_ui.feature)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_fetch(app, pilot)
        await pilot.press("escape", "home")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        footer = dashboard.query_one(KeyFooter).render().plain
        assert "m) merge" in footer and "f) fast-forward" in footer and "F) fetch --all" in footer

        await pilot.press("m")
        setup = current_screen(app)
        assert isinstance(setup, OperationSetup)
        assert setup.kind == "merge" and setup.source.name == "origin/deploy4" and setup.destination.name == "deploy4"
        await pilot.press("escape", "f")
        if diverged:
            assert current_screen(app) is dashboard
            assert "diverged" in str(dashboard.query_one(ReasonBanner).content)
            assert git(fixture.demo.main, fixture.demo.env, "rev-parse", "HEAD") == fixture.demo.main_tip
        else:
            assert isinstance(current_screen(app), ConfirmDialog)
            await pilot.press("left", "enter")
            assert isinstance(current_screen(app), OperationResult)
            assert git(fixture.demo.main, fixture.demo.env, "rev-parse", "HEAD") == fixture.incoming
            assert git(fixture.demo.feature, fixture.demo.env, "rev-parse", "HEAD") == fixture.demo.branch_tip
