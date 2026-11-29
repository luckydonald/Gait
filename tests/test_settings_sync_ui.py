"""Review the AI tool settings sync in the terminal UI."""

import asyncio
from functools import partial

import pytest
from textual.pilot import Pilot
from textual.widgets import Input, Static

from gait.core.git.repo import Repository
from gait.core.sequencer import Sequencer
from gait.core.settings_sync import SYNC_LIBRARY, sync_settings
from gait.ui.app import GaitApp
from gait.ui.dialogs.settings_sync import SettingsSyncDialog
from gait.ui.screens.checkout_changes import CheckoutChanges, StagedCommitDialog
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.progress import Progress
from gait.ui.screens.result import OperationResult
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner
from tests.fixtures.demo_repo import git, write
from tests.fixtures.settings_repo import CLAUDE, FEATURE, SHARED, SettingsRepo, allow, forget
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_sequencer import plan_for
from tests.test_settings_sync import settings_repo as settings_repo
from tests.test_settings_sync import stop_git_rebase
from tests.test_skeleton import SnapCompare


@pytest.fixture(autouse=True)
def quiet_ui(stable_ui: object) -> None:
    pass


async def wait_for[S](app: GaitApp, pilot: Pilot[None], kind: type[S]) -> S:
    async with asyncio.timeout(15):
        while True:
            screen: object = current_screen(app)
            if isinstance(screen, kind):
                break
            await pilot.pause(0.05)
    await pilot.pause()
    return screen


async def push_lossy_progress(settings: SettingsRepo, app: GaitApp) -> None:
    sequencer = Sequencer(app.view.repo)
    plan = await plan_for(sequencer.repo, "rebase", FEATURE)
    app.operation = await sequencer.start(plan)
    app.push_screen(Progress(app.operation, plan.commits))


@pytest.mark.parametrize(("key", "commands"), [("a", ["ls", "curl"]), ("s", ["ls"])])
async def test_progress_asks_before_a_lossy_sync(settings_repo: SettingsRepo, key: str, commands: list[str]) -> None:
    settings_repo.branch(partial(forget, command="curl"))
    app = GaitApp(settings_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await push_lossy_progress(settings_repo, app)
        dialog = await wait_for(app, pilot, SettingsSyncDialog)
        assert dialog.report.lossy
        assert "restored:" in dialog.report.losses()

        await pilot.press("escape")
        progress = await wait_for(app, pilot, Progress)
        assert "c) review" in str(progress.query_one(ReasonBanner).render())
        assert git(settings_repo.main, settings_repo.demo.env, "log", "-1", "--format=%s") == "Move on"

        await pilot.press("c")
        await wait_for(app, pilot, SettingsSyncDialog)
        await pilot.press(key)
        result = await wait_for(app, pilot, OperationResult)
        assert ("AI tool settings synced in 1 commit(s)" in result.summary().plain) == (key == "a")
    assert settings_repo.committed_commands("HEAD") == commands


async def test_continuing_an_adopted_rebase_asks_before_a_lossy_sync(settings_repo: SettingsRepo) -> None:
    settings_repo.branch(partial(forget, command="curl"), conflict=True)
    stop_git_rebase(settings_repo)
    app = GaitApp(settings_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        await app.run_continue_check(dashboard)
        await wait_for(app, pilot, SettingsSyncDialog)
        await pilot.press("a")
        await wait_for(app, pilot, OperationResult)
    assert settings_repo.committed_commands("HEAD") == ["ls", "curl"]


async def open_staged_drift(settings: SettingsRepo, app: GaitApp, pilot: Pilot[None]) -> CheckoutChanges:
    await pilot.pause()
    allow(settings.main, "make")
    git(settings.main, settings.demo.env, "add", "--", CLAUDE)
    app.push_screen(CheckoutChanges(await Repository.open(settings.main), "The checkout"))
    return await wait_for(app, pilot, CheckoutChanges)


async def submit_message(app: GaitApp, pilot: Pilot[None]) -> None:
    dialog = await wait_for(app, pilot, StagedCommitDialog)
    dialog.query_one(Input).value = "Allow make"
    await pilot.press("enter")
    await wait_for(app, pilot, CheckoutChanges)


@pytest.mark.parametrize(("key", "synced"), [("a", True), ("s", False)])
async def test_commit_staged_offers_the_sync(settings_repo: SettingsRepo, key: str, synced: bool) -> None:
    app = GaitApp(settings_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_staged_drift(settings_repo, app, pilot)
        await pilot.press("c")
        dialog = await wait_for(app, pilot, SettingsSyncDialog)
        assert not dialog.report.lossy
        assert "Nothing gets lost." in str(dialog.query_one("#settings-sync-summary", Static).render())
        assert "a) apply sync" in dialog.query_one(KeyFooter).render().plain

        await pilot.press(key)
        await submit_message(app, pilot)
    assert ("make" in settings_repo.committed_commands("HEAD")) == synced
    assert git(settings_repo.main, settings_repo.demo.env, "log", "-1", "--format=%s") == "Allow make"
    assert (settings_repo.run_sync(settings_repo.main, "--check").returncode == 0) == synced


async def test_cancelling_the_sync_commits_nothing(settings_repo: SettingsRepo) -> None:
    app = GaitApp(settings_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_staged_drift(settings_repo, app, pilot)
        before = git(settings_repo.main, settings_repo.demo.env, "rev-parse", "HEAD")
        await pilot.press("c")
        await wait_for(app, pilot, SettingsSyncDialog)
        await pilot.press("escape")
        await wait_for(app, pilot, CheckoutChanges)
    assert git(settings_repo.main, settings_repo.demo.env, "rev-parse", "HEAD") == before
    assert "make" not in (settings_repo.main / SHARED).read_text(encoding="utf-8")


async def test_sync_is_not_applied_after_the_settings_changed(settings_repo: SettingsRepo) -> None:
    app = GaitApp(settings_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_staged_drift(settings_repo, app, pilot)
        await pilot.press("c")
        await wait_for(app, pilot, SettingsSyncDialog)
        allow(settings_repo.main, "cat")
        await pilot.press("a")
        changes = await wait_for(app, pilot, CheckoutChanges)
        assert "changed while reviewing" in str(changes.query_one(ReasonBanner).render())
    assert "make" not in (settings_repo.main / SHARED).read_text(encoding="utf-8")


async def test_broken_script_warns_and_still_commits(settings_repo: SettingsRepo) -> None:
    write(settings_repo.main, (SYNC_LIBRARY / "api.py").as_posix(), "raise RuntimeError('broken api')\n")
    app = GaitApp(settings_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        changes = await open_staged_drift(settings_repo, app, pilot)
        await pilot.press("c")
        await wait_for(app, pilot, StagedCommitDialog)
        assert "broken api" in str(changes.query_one(ReasonBanner).render())
        await submit_message(app, pilot)
    assert git(settings_repo.main, settings_repo.demo.env, "log", "-1", "--format=%s") == "Allow make"


@pytest.mark.parametrize("size", [(100, 30), (51, 21)])
def test_settings_sync_dialog_snapshot(
    settings_repo: SettingsRepo, snap_compare: SnapCompare, size: tuple[int, int],
) -> None:
    app = GaitApp(settings_repo.main)

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.pause()
        forget(settings_repo.main, "curl")
        git(settings_repo.main, settings_repo.demo.env, "add", "--", SHARED)
        preview = await sync_settings(app.view.repo, apply=False)
        app.push_screen(SettingsSyncDialog(preview.report))
        await wait_for(app, pilot, SettingsSyncDialog)

    assert snap_compare(app, terminal_size=size, run_before=drive)
