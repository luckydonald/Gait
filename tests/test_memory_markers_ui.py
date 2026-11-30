"""Confirm memory deletions in the terminal UI."""

import pytest
from textual.pilot import Pilot
from textual.widgets import Input, Static

from gait.core.git.repo import Repository
from gait.core.memory_markers import MARKER_SCRIPT, MemoryReview, MissingMarker
from gait.core.sequencer import Sequencer
from gait.ui.app import GaitApp
from gait.ui.dialogs.memory_delete import MemoryDeleteDialog
from gait.ui.screens.checkout_changes import CheckoutChanges, StagedCommitDialog
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.progress import Progress
from gait.ui.screens.result import OperationResult
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner
from tests.fixtures.demo_repo import git
from tests.fixtures.memory_repo import FEATURE, NOTE, NOTE_MARKER, OTHER, OTHER_MARKER, MemoryRepo, delete
from tests.test_memory_markers import memory_repo as memory_repo
from tests.test_memory_markers import stop_for_review, stop_git
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_sequencer import plan_for
from tests.test_settings_sync_ui import wait_for
from tests.test_skeleton import SnapCompare


@pytest.fixture(autouse=True)
def quiet_ui(stable_ui: object) -> None:
    pass


async def push_progress(memory: MemoryRepo, app: GaitApp) -> None:
    sequencer = Sequencer(app.view.repo)
    plan = await plan_for(sequencer.repo, "rebase", FEATURE)
    app.operation = await sequencer.start(plan)
    app.push_screen(Progress(app.operation, plan.commits))


async def test_progress_marks_a_replayed_deletion_without_asking(memory_repo: MemoryRepo) -> None:
    memory_repo.forget_note()
    memory_repo.install_hook()
    app = GaitApp(memory_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await push_progress(memory_repo, app)
        result = await wait_for(app, pilot, OperationResult)
        assert "memory deletion markers added in 1 commit(s)" in result.summary().plain
    assert memory_repo.message().endswith(NOTE_MARKER)


async def test_progress_asks_before_a_new_deletion(memory_repo: MemoryRepo) -> None:
    sequencer = await stop_for_review(memory_repo)
    env = memory_repo.demo.env
    state = sequencer.active_state()
    commits = tuple(await sequencer.repo.log(state.commits[0], 1))
    app = GaitApp(memory_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.operation = state
        app.push_screen(Progress(state, commits))
        dialog = await wait_for(app, pilot, MemoryDeleteDialog)
        assert OTHER_MARKER in str(dialog.query_one("#memory-delete-markers", Static).render())
        assert "a) add markers and commit" in dialog.query_one(KeyFooter).render().plain

        await pilot.press("escape")
        progress = await wait_for(app, pilot, Progress)
        assert "c) review" in str(progress.query_one(ReasonBanner).render())
        assert git(memory_repo.main, env, "log", "-1", "--format=%s") == "Move on"

        await pilot.press("c")
        await wait_for(app, pilot, MemoryDeleteDialog)
        await pilot.press("a")
        await wait_for(app, pilot, OperationResult)
    assert memory_repo.message().endswith(OTHER_MARKER)


async def test_continuing_an_adopted_merge_asks_before_a_new_deletion(memory_repo: MemoryRepo) -> None:
    memory_repo.branch(lambda checkout: None, conflict=True)
    stop_git(memory_repo, "merge", FEATURE)
    delete(memory_repo.main, memory_repo.demo.env, OTHER)
    memory_repo.install_hook()
    app = GaitApp(memory_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        await app.run_continue_check(dashboard)
        await wait_for(app, pilot, MemoryDeleteDialog)
        await pilot.press("a")
        await wait_for(app, pilot, OperationResult)
    assert OTHER_MARKER in memory_repo.message().splitlines()


async def open_staged_deletion(memory: MemoryRepo, app: GaitApp, pilot: Pilot[None]) -> CheckoutChanges:
    await pilot.pause()
    delete(memory.main, memory.demo.env, NOTE)
    app.push_screen(CheckoutChanges(await Repository.open(memory.main), "The checkout"))
    changes = await wait_for(app, pilot, CheckoutChanges)
    await pilot.press("c")
    return changes


async def test_commit_staged_lists_and_adds_the_markers(memory_repo: MemoryRepo) -> None:
    memory_repo.install_hook()
    app = GaitApp(memory_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_staged_deletion(memory_repo, app, pilot)
        dialog = await wait_for(app, pilot, StagedCommitDialog)
        assert dialog.markers == (NOTE_MARKER,)
        assert "↑↓) scroll markers" in dialog.query_one(KeyFooter).render().plain
        dialog.query_one(Input).value = "Forget the note"
        await pilot.press("enter")
        await wait_for(app, pilot, CheckoutChanges)
    assert memory_repo.message() == f"Forget the note\n\n{NOTE_MARKER}"


async def test_commit_staged_rejects_changed_markers(memory_repo: MemoryRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    app = GaitApp(memory_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await open_staged_deletion(memory_repo, app, pilot)
        dialog = await wait_for(app, pilot, StagedCommitDialog)
        script = memory_repo.main / MARKER_SCRIPT
        text = script.read_text(encoding="utf-8").replace('"Deleted Memory: "', '"Removed Memory: "')
        script.write_text(text, encoding="utf-8")
        dialog.query_one(Input).value = "Forget the note"
        await pilot.press("enter")
        changes = await wait_for(app, pilot, CheckoutChanges)
        assert "markers changed" in str(changes.query_one(ReasonBanner).render())
    assert memory_repo.message() == "Add the memories"


async def test_commit_staged_explains_the_failed_hook_of_an_outdated_script(memory_repo: MemoryRepo) -> None:
    script = memory_repo.main / MARKER_SCRIPT
    script.write_text(script.read_text(encoding="utf-8").replace("API_VERSION = 1\n", ""), encoding="utf-8")
    memory_repo.install_hook()
    app = GaitApp(memory_repo.main)
    async with app.run_test(size=(100, 30)) as pilot:
        changes = await open_staged_deletion(memory_repo, app, pilot)
        dialog = await wait_for(app, pilot, StagedCommitDialog)
        assert not dialog.markers
        dialog.query_one(Input).value = "Forget the note"
        await pilot.press("enter")
        await wait_for(app, pilot, CheckoutChanges)
        assert "too old" in str(changes.query_one(ReasonBanner).render())
    assert memory_repo.message() == "Add the memories"


DIFF = f"""diff --git a/{OTHER} b/{OTHER}
deleted file mode 100644
--- a/{OTHER}
+++ /dev/null
@@ -1 +0,0 @@
-A learning which should not get lost.
"""


@pytest.mark.parametrize("size", [(100, 30), (51, 21)])
def test_memory_delete_dialog_snapshot(memory_repo: MemoryRepo, snap_compare: SnapCompare, size: tuple[int, int]) -> None:
    app = GaitApp(memory_repo.main)
    review = MemoryReview((MissingMarker(marker=OTHER_MARKER, paths=(OTHER,)),), DIFF)

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.pause()
        app.push_screen(MemoryDeleteDialog(review))
        await wait_for(app, pilot, MemoryDeleteDialog)

    assert snap_compare(app, terminal_size=size, run_before=drive)


@pytest.mark.parametrize("size", [(100, 30), (51, 21)])
def test_staged_markers_dialog_snapshot(memory_repo: MemoryRepo, snap_compare: SnapCompare, size: tuple[int, int]) -> None:
    app = GaitApp(memory_repo.main)
    markers = tuple(f"Deleted Memory: feedback_a_rather_long_memory_name_{index}.md" for index in range(8))

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.pause()
        app.push_screen(StagedCommitDialog(8, markers))
        await wait_for(app, pilot, StagedCommitDialog)

    assert snap_compare(app, terminal_size=size, run_before=drive)
