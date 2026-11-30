"""Offer to remove rejected trailer lines in the terminal UI."""

import pytest
from textual.pilot import Pilot
from textual.widgets import Static

from gait.core.commit_trailers import TrailerCheck, TrailerReview
from gait.core.sequencer import Sequencer
from gait.ui.app import GaitApp
from gait.ui.dialogs.trailer_remove import TrailerRemoveDialog
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.progress import Progress
from gait.ui.screens.result import OperationResult
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner
from tests.fixtures.trailer_repo import AUTHOR, FEATURE, SESSION, TrailerRepo
from tests.test_commit_trailers import stop_git
from tests.test_commit_trailers import trailer_repo as trailer_repo
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_sequencer import plan_for
from tests.test_settings_sync_ui import wait_for
from tests.test_skeleton import SnapCompare


@pytest.fixture(autouse=True)
def quiet_ui(stable_ui: object) -> None:
    pass


async def push_progress(trailers: TrailerRepo, app: GaitApp) -> None:
    sequencer = Sequencer(app.view.repo)
    plan = await plan_for(sequencer.repo, "rebase", FEATURE)
    app.operation = await sequencer.start(plan)
    app.push_screen(Progress(app.operation, plan.commits))


async def test_progress_offers_to_remove_the_lines(trailer_repo: TrailerRepo) -> None:
    trailer_repo.branch(f"One\n\n{SESSION}", f"Two\n\n{AUTHOR}")
    trailer_repo.install_hook()
    app = GaitApp(trailer_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await push_progress(trailer_repo, app)
        dialog = await wait_for(app, pilot, TrailerRemoveDialog)
        assert SESSION in str(dialog.query_one("#trailer-remove-lines", Static).render())
        footer = dialog.query_one(KeyFooter).render().plain
        assert "r) remove and commit" in footer and "a) remove from all further commits" in footer

        await pilot.press("escape")
        progress = await wait_for(app, pilot, Progress)
        assert "c) review" in str(progress.query_one(ReasonBanner).render())

        await pilot.press("c")
        await wait_for(app, pilot, TrailerRemoveDialog)
        await pilot.press("a")
        result = await wait_for(app, pilot, OperationResult)
        assert "trailer lines removed from 2 commit message(s)" in result.summary().plain
    assert [trailer_repo.message(f"HEAD~{index}") for index in range(2)] == ["Two", "One"]


async def test_last_commit_only_offers_this_one(trailer_repo: TrailerRepo) -> None:
    trailer_repo.branch(f"One\n\n{SESSION}")
    trailer_repo.install_hook()
    app = GaitApp(trailer_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await push_progress(trailer_repo, app)
        dialog = await wait_for(app, pilot, TrailerRemoveDialog)
        assert "all further" not in dialog.query_one(KeyFooter).render().plain
        await pilot.press("a")
        await pilot.pause()
        assert app.screen is dialog

        await pilot.press("r")
        await wait_for(app, pilot, OperationResult)
    assert trailer_repo.message() == "One"


async def test_continuing_an_adopted_merge_offers_to_remove_the_lines(trailer_repo: TrailerRepo) -> None:
    trailer_repo.branch("One", conflict=True)
    stop_git(trailer_repo, "merge", "-m", f"Merge it\n\n{SESSION}", FEATURE)
    trailer_repo.install_hook()
    app = GaitApp(trailer_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        await app.run_continue_check(dashboard)
        await wait_for(app, pilot, TrailerRemoveDialog)
        await pilot.press("r")
        await wait_for(app, pilot, OperationResult)
    assert SESSION not in trailer_repo.message() and trailer_repo.message().startswith("Merge it")


MESSAGE = "[backend] models: ai: Run: Added models for the cool feature.\n\nA body which is long enough to wrap in a small window.\n"


@pytest.mark.parametrize("size", [(100, 30), (51, 21)])
def test_trailer_remove_dialog_snapshot(trailer_repo: TrailerRepo, snap_compare: SnapCompare, size: tuple[int, int]) -> None:
    app = GaitApp(trailer_repo.main)
    check = TrailerCheck(removed=(AUTHOR, SESSION), message=MESSAGE, remaining=(), rejection="rejected: ")

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.pause()
        app.push_screen(TrailerRemoveDialog(TrailerReview(check, more=True)))
        await wait_for(app, pilot, TrailerRemoveDialog)

    assert snap_compare(app, terminal_size=size, run_before=drive)
