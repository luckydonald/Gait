"""Exercise S33 navigation, reloads, and commit handoff to the split view."""

import asyncio
from collections.abc import Callable

import pytest
from textual.pilot import Pilot

from gait.ui.app import GaitApp
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.fetch import FetchScreen
from gait.ui.screens.history import CommitList
from gait.ui.screens.pull import PullScreen
from gait.ui.screens.remotes import Remotes
from gait.ui.screens.result import OperationResult
from gait.ui.widgets.chrome import KeyFooter
from tests.fixtures.demo_repo import DemoRepo, git
from tests.test_fetch_pull import local_upstream
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare

ORIGIN_MAIN = "refs/remotes/origin/deploy4"
ORIGIN_FEATURE = "refs/remotes/origin/feature/rss"


async def wait_until(pilot: Pilot[None], condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(15):
        while not condition():
            await pilot.pause(0.05)


async def open_remotes(app: GaitApp, pilot: Pilot[None], *keys: str) -> Remotes:
    await pilot.press(*(keys or ("o",)))
    await wait_until(pilot, lambda: isinstance(screen := current_screen(app), Remotes) and bool(screen.listing.rows))
    screen = current_screen(app)
    assert isinstance(screen, Remotes)
    return screen


def row_text(remotes: Remotes, key: str) -> str:
    return next((row.label.plain for row in remotes.listing.rows if row.key == key), "")


def configure_remotes(demo: DemoRepo) -> None:
    local_upstream(demo)
    git(demo.main, demo.env, "fetch", "--quiet", "--", "origin")
    git(demo.main, demo.env, "remote", "set-url", "origin", "../remote-source")
    git(demo.main, demo.env, "remote", "add", "unfetched", "https://sample-user:sample-token@example.invalid/repo.git")


async def test_remotes_displays_tracking_counts_and_redacts_credentials(stable_ui: DemoRepo) -> None:
    configure_remotes(stable_ui)
    git(stable_ui.main, stable_ui.env, "branch", "mirror", "HEAD~1")
    git(stable_ui.main, stable_ui.env, "branch", "--set-upstream-to=origin/deploy4", "mirror")
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        screen = await open_remotes(app, pilot)
        rows = screen.listing.rows
        assert [row.key for row in rows] == ["remote:origin", ORIGIN_MAIN, ORIGIN_FEATURE, "remote:unfetched", "empty:unfetched"]
        assert [row.selectable for row in rows] == [False, True, True, False, False]
        assert "../remote-source" in rows[0].label.plain
        assert "deploy4 ↓3 ↑3" in rows[1].label.plain and "mirror ↓3 ↑2" in rows[1].label.plain
        assert rows[2].label.plain.strip() == "feature/rss   untracked"
        assert any(span.style == "dim" for span in rows[2].label.spans)
        assert rows[3].label.plain == "unfetched   https://example.invalid/repo.git"
        assert rows[4].label.plain.strip() == "No fetched branches."
        assert "p) pull current branch" in screen.query_one(KeyFooter).render().plain
        await pilot.press("home", "down", "down")
        assert screen.listing.selected and screen.listing.selected.key == ORIGIN_FEATURE


@pytest.mark.parametrize("size", [(51, 21), (100, 24), (100, 30)])
async def test_remotes_shortcut_and_compact_footer(stable_ui: DemoRepo, size: tuple[int, int]) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=size) as pilot:
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        footer = dashboard.query_one(KeyFooter)
        assert ("o) remotes" in footer.render().plain) == (size == (100, 30))
        remotes = await open_remotes(app, pilot)
        assert not remotes.listing.selected
        assert row_text(remotes, "no-remotes") == "No remotes configured."
        await pilot.press("escape", "left")
        await wait_until(pilot, lambda: dashboard.focus_level == 0)
        await pilot.press("o")
        assert current_screen(app) is dashboard
        await pilot.press("right", "right")
        await wait_until(pilot, lambda: dashboard.focus_level == 2)
        await open_remotes(app, pilot)
        await pilot.press("escape", "right")
        await wait_until(pilot, lambda: dashboard.focus_level == 3)
        await pilot.press("o")
        assert current_screen(app) is dashboard
        await open_remotes(app, pilot, "a", "o")
        await pilot.press("escape")
        assert current_screen(app) is dashboard and dashboard.focus_level == 3


@pytest.mark.parametrize("ref", [ORIGIN_MAIN, ORIGIN_FEATURE])
async def test_remotes_commit_history_back_and_split_view(stable_ui: DemoRepo, ref: str) -> None:
    configure_remotes(stable_ui)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        remotes = await open_remotes(app, pilot)
        assert app.view.incoming_main is not None
        await pilot.press("home" if ref == ORIGIN_MAIN else "end")
        await pilot.press("enter")
        await wait_until(pilot, lambda: isinstance(current_screen(app), CommitList))
        history = current_screen(app)
        assert isinstance(history, CommitList) and history.ref == ref
        await pilot.press("escape")
        await wait_until(pilot, lambda: current_screen(app) is remotes)
        assert remotes.listing.selected and remotes.listing.selected.key == ref
        await pilot.press("enter")
        await wait_until(pilot, lambda: isinstance(current_screen(app), CommitList))
        history = current_screen(app)
        assert isinstance(history, CommitList)
        await pilot.press("down")
        chosen = history.saved.selection

        await pilot.press("f11")
        await wait_until(pilot, lambda: isinstance(screen := current_screen(app), Dashboard) and screen.focus_level == 2)
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        assert dashboard.selected_checkout and dashboard.selected_checkout.key == ref
        assert dashboard.selected_commit and dashboard.selected_commit.sha == chosen
        await pilot.press("enter")
        await wait_until(pilot, lambda: isinstance(current_screen(app), CommitList))
        reopened = current_screen(app)
        assert isinstance(reopened, CommitList) and reopened.ref == ref


async def test_remotes_reload_after_fetch_and_pull_of_current_branch(stable_ui: DemoRepo) -> None:
    fixture = local_upstream(stable_ui, diverged=False)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        remotes = await open_remotes(app, pilot)
        assert "deploy4 ↓0 ↑0" in row_text(remotes, ORIGIN_MAIN)
        await pilot.press("f")
        await wait_until(pilot, lambda: isinstance(screen := current_screen(app), FetchScreen) and not screen.fetching)
        await pilot.press("escape")
        await wait_until(pilot, lambda: "deploy4 ↓2 ↑0" in row_text(remotes, ORIGIN_MAIN))
        assert current_screen(app) is remotes and row_text(remotes, ORIGIN_FEATURE)
        await pilot.press("end")
        assert remotes.listing.selected and remotes.listing.selected.key == ORIGIN_FEATURE

        await pilot.press("p")
        await wait_until(pilot, lambda: isinstance(current_screen(app), PullScreen))
        pull = current_screen(app)
        assert isinstance(pull, PullScreen) and pull.preview.local.name == "deploy4"
        assert pull.preview.upstream.ref == ORIGIN_MAIN
        await pilot.press("end", "enter")
        await wait_until(pilot, lambda: isinstance(current_screen(app), OperationResult))
        await pilot.press("escape")
        await wait_until(pilot, lambda: current_screen(app) is remotes and "deploy4 ↓0 ↑0" in row_text(remotes, ORIGIN_MAIN))
        assert git(stable_ui.main, stable_ui.env, "rev-parse", "HEAD") == fixture.incoming
        assert remotes.listing.selected and remotes.listing.selected.key == ORIGIN_FEATURE


@pytest.mark.parametrize("size", [(39, 21), (51, 21), (100, 30)])
def test_remotes_snapshot(stable_ui: DemoRepo, size: tuple[int, int], snap_compare: SnapCompare) -> None:
    configure_remotes(stable_ui)
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        await open_remotes(app, pilot)

    assert snap_compare(app, terminal_size=size, run_before=drive)
