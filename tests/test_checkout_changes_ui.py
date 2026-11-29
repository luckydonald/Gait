"""Worktree blockers open the affected checkout and keep the retry path available."""

import asyncio
from pathlib import Path

import pytest
from textual.pilot import Pilot
from textual.widgets import Input

from gait.core.git.repo import Repository
from gait.core.operation import prepare_operation
from gait.core.sequencer import Sequencer
from gait.ui.app import GaitApp
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.screens.checkout_changes import CheckoutChanges, CheckoutDiff, StagedCommitDialog
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.preview import OperationPreview
from gait.ui.screens.progress import Progress
from gait.ui.screens.result import OperationResult
from gait.ui.widgets.chrome import KeyFooter
from tests.fixtures.demo_repo import DemoRepo, commit, git
from tests.test_fetch_pull import local_upstream
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui


async def confirm_remote_fast_forward(pilot: Pilot[None], app: GaitApp) -> None:
    await pilot.press("home", "f")
    assert isinstance(current_screen(app), ConfirmDialog)
    await pilot.press("left", "enter")


def select_file(viewer: CheckoutChanges, path: str) -> None:
    index = next(index for index, row in enumerate(viewer.listing.rows) if row.key == f"file:{path}")
    viewer.listing.go(index)


async def test_fast_forward_blocker_views_and_manages_destination_changes(stable_ui: DemoRepo) -> None:
    local_upstream(stable_ui, diverged=False)
    main = await Repository.open(stable_ui.main)
    await main.git.run("fetch", "--", "origin")
    tracked = main.root / "bot/start.py"
    tracked.write_text("LOCAL = True\n", encoding="utf-8")
    await main.git.run("add", "--", "bot/start.py")
    tracked.write_text("LOCAL = False\n", encoding="utf-8")
    nested = main.root / "notes"
    nested.mkdir()
    (nested / "keep.txt").write_text("keep untracked\n", encoding="utf-8")
    (nested / "stage.txt").write_text("stage for commit\n", encoding="utf-8")

    app = GaitApp(stable_ui.feature)
    async with app.run_test(size=(100, 24)) as pilot:
        await confirm_remote_fast_forward(pilot, app)
        changes = current_screen(app)
        assert isinstance(changes, CheckoutChanges)
        assert changes.repo.root == main.root
        assert changes.description == "The fast-forward destination"
        assert "autostash" not in changes.query_one(KeyFooter).render().plain
        assert await main.resolve("HEAD") == stable_ui.main_tip

        select_file(changes, "bot/start.py")
        await pilot.press("enter")
        diff = current_screen(app)
        assert isinstance(diff, CheckoutDiff)
        assert "+LOCAL = True" in diff.staged
        assert "+LOCAL = False" in diff.unstaged
        await pilot.press("escape", "r", "enter")
        assert tracked.read_text(encoding="utf-8") == "LOCAL = False\n"
        await pilot.press("r", "left", "enter")
        assert tracked.read_text(encoding="utf-8") == "LOCAL = True\n"
        await pilot.press("u", "r", "left", "enter")
        assert "LOCAL" not in tracked.read_text(encoding="utf-8")

        await pilot.press("enter")
        assert changes.directory == Path("notes")
        select_file(changes, "notes/stage.txt")
        await pilot.press("enter")
        diff = current_screen(app)
        assert isinstance(diff, CheckoutDiff)
        assert "+stage for commit" in diff.unstaged
        await pilot.press("escape", "s")
        assert "notes/stage.txt" in await main.git.text("diff", "--cached", "--name-only")
        await pilot.press("u")
        assert not await main.git.text("diff", "--cached", "--name-only")
        assert (nested / "stage.txt").exists()

        tracked.write_text("LOCAL = True\n", encoding="utf-8")
        await pilot.press("backspace")
        select_file(changes, "bot/start.py")
        await pilot.press("U", "left", "enter")
        assert tracked.read_text(encoding="utf-8") == "LOCAL = True\n"
        assert "D\tbot/start.py" in await main.git.text("diff", "--cached", "--name-status")
        await pilot.press("c")
        dialog = current_screen(app)
        assert isinstance(dialog, StagedCommitDialog)
        dialog.query_one(Input).value = "Stop tracking startup"
        await pilot.press("enter")
        assert current_screen(app) is changes
        assert (await main.log(limit=1))[0].subject == "Stop tracking startup"
        assert await main.git.text("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD") == "bot/start.py\n"
        assert {entry.path for entry in (await main.status(all_untracked=True)).entries} == {
            Path("bot/start.py"), Path("notes/keep.txt"), Path("notes/stage.txt"),
        }
        assert await main.resolve("feature/polls") == stable_ui.branch_tip
        await pilot.press("escape")
        assert isinstance(current_screen(app), Dashboard)


async def test_finishing_replay_can_retry_after_restoring_destination(stable_ui: DemoRepo) -> None:
    feature = await Repository.open(stable_ui.feature)
    git(stable_ui.feature, stable_ui.env, "reset", "--keep", stable_ui.main_tip)
    tip = commit(stable_ui.feature, stable_ui.env, "Add a guide", {"guide.md": "# Guide\n"})
    branches = {item.name: item for item in await feature.branches()}
    plan = await prepare_operation(feature, "rebase", branches["feature/polls"], branches["deploy4"])
    await Sequencer(feature).start(plan)
    tracked = stable_ui.main / "bot/start.py"
    tracked.write_text("LOCAL = True\n", encoding="utf-8")
    app = GaitApp(stable_ui.feature)
    async with app.run_test(size=(100, 24)) as pilot:
        await pilot.press("c")
        for _ in range(60):
            if isinstance(current_screen(app), CheckoutChanges):
                break
            await pilot.pause(0.05)
        changes = current_screen(app)
        assert isinstance(changes, CheckoutChanges)
        assert changes.repo.root == stable_ui.main
        assert await feature.resolve("deploy4") == stable_ui.main_tip
        await pilot.press("r", "left", "enter", "escape")
        assert isinstance(current_screen(app), Progress)
        await pilot.press("c")
        for _ in range(60):
            if isinstance(current_screen(app), OperationResult):
                break
            await pilot.pause(0.05)
        result = current_screen(app)
        assert isinstance(result, OperationResult) and not result.failed
        assert await feature.resolve("deploy4") == await feature.resolve("feature/polls")
        assert (await feature.log(limit=1))[0].subject == "Add a guide"
        assert await feature.resolve(f"bak/{tip}") == tip


@pytest.mark.parametrize("already_started", [False, True])
async def test_rebase_fast_forward_autostashes_destination(stable_ui: DemoRepo, already_started: bool) -> None:
    main = await Repository.open(stable_ui.main)
    feature = await Repository.open(stable_ui.feature)
    git(stable_ui.feature, stable_ui.env, "reset", "--keep", stable_ui.main_tip)
    commit(stable_ui.feature, stable_ui.env, "Add a guide", {"guide.md": "# Guide\n"})
    (main.root / "old.txt").write_text("Already stashed\n", encoding="utf-8")
    await main.git.run("stash", "push", "--include-untracked", "-m", "Existing stash")
    existing_stash = await main.resolve("refs/stash")
    if already_started:
        branches = {item.name: item for item in await feature.branches()}
        plan = await prepare_operation(feature, "rebase", branches["feature/polls"], branches["deploy4"])
        await Sequencer(feature).start(plan)

    tracked = main.root / "bot/start.py"
    tracked.write_text("STAGED = True\n", encoding="utf-8")
    await main.git.run("add", "--", "bot/start.py")
    tracked.write_text("UNSTAGED = True\n", encoding="utf-8")
    untracked = main.root / "local.txt"
    untracked.write_text("Keep this\n", encoding="utf-8")

    app = GaitApp(stable_ui.feature)
    async with app.run_test(size=(100, 24)) as pilot:
        if already_started:
            await pilot.press("c")
        else:
            await pilot.press("r", "s")
            assert isinstance(current_screen(app), OperationPreview)
            await pilot.press("s")
        async with asyncio.timeout(8):
            while not isinstance(current_screen(app), CheckoutChanges):
                await pilot.pause(0.05)
        changes = current_screen(app)
        assert isinstance(changes, CheckoutChanges)
        assert "a) autostash" in changes.query_one(KeyFooter).render().plain
        assert changes.repo.root == main.root
        await pilot.press("a")
        async with asyncio.timeout(8):
            while not isinstance(current_screen(app), OperationResult):
                await pilot.pause(0.05)
        result = current_screen(app)
        assert isinstance(result, OperationResult) and not result.failed
        assert "Restored the destination autostash." in result.summary().plain

    assert await main.resolve("HEAD") == await feature.resolve("HEAD")
    assert (await main.log(limit=1))[0].subject == "Add a guide"
    assert (await main.git.text("stash", "list", "--format=%H")).splitlines() == [existing_stash]
    assert await main.git.text("show", ":bot/start.py") == "STAGED = True\n"
    assert tracked.read_text(encoding="utf-8") == "UNSTAGED = True\n"
    assert untracked.read_text(encoding="utf-8") == "Keep this\n"
