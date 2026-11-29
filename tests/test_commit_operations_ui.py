"""Pilot the commit selection, rewrite and cherry-pick screens."""

from pathlib import Path

import pytest
from textual.pilot import Pilot

from gait.core.git.repo import Repository
from gait.core.operation import OperationPlan
from gait.core.sequencer import Sequencer
from gait.ui.app import GaitApp
from gait.ui.dialogs.cherry import CherryDialog
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.dialogs.path_picker import PathPicker
from gait.ui.dialogs.picker import PickerDialog
from gait.ui.screens.editor import EditorPreview, EditorWatch
from gait.ui.screens.progress import Progress
from gait.ui.screens.recent import RecentCommits
from gait.ui.screens.rename import RenameReview
from tests.fixtures.demo_repo import DemoRepo
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare


async def test_path_picker_takes_and_submits_directory(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    values: list[str | None] = []
    async with app.run_test(size=(100, 30)) as pilot:
        picker = PathPicker(stable_ui.main.parent, "DTB")
        app.push_screen(picker, values.append)
        await pilot.pause()
        await pilot.press("tab")
        assert picker.field.value == "DTB-polls/"
        assert not values
        await pilot.press("shift+enter")
        assert values == [str(stable_ui.feature)]


@pytest.mark.parametrize("screen_id", [
    "S20", "S20a", "S21-file", "S21", "S21-confirm", "S22", "S22-target", "S22a", "S22a-branch", "S05-cherry", "S30", "S30-taken",
])
def test_commit_operations_snapshot(
    screen_id: str, stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch, snap_compare: SnapCompare, request: pytest.FixtureRequest,
) -> None:
    app = GaitApp(stable_ui.main)

    def tempdir(*, prefix: str) -> str:
        path = stable_ui.main.parent / (prefix + "fixture")
        path.mkdir()
        return str(path)

    monkeypatch.setattr("gait.core.editing.excerpt.mkdtemp", tempdir)
    monkeypatch.setattr("gait.core.editing.excerpt.getpid", lambda: 4711)

    async def drive(pilot: Pilot[None]) -> None:
        repo = await Repository.open(stable_ui.main)
        if screen_id.startswith("S30"):
            app.push_screen(PathPicker(stable_ui.main.parent, "D"))
            await pilot.pause()
            if screen_id == "S30-taken":
                await pilot.press("enter")
            return
        await repo.git.run("remote", "add", "base", str(stable_ui.main))
        branches = {branch.name: branch for branch in await repo.branches()}
        source = branches["feature/polls"]
        main = branches["deploy4"]
        if screen_id == "S20a":
            await app.show_recent(main)
            await pilot.pause()
            screen = current_screen(app)
            assert isinstance(screen, RecentCommits)
            merge = next(item for item in screen.commits if len(item.parents) > 1)
            screen.listing.go(next(index for index, row in enumerate(screen.listing.rows) if row.key == merge.sha))
            await pilot.press("right")
            assert len(screen.children_by_merge[merge.sha]) == 1
            child = screen.children_by_merge[merge.sha][0]
            row = next(row for row in screen.listing.rows if row.key == child.sha)
            assert any(span.style == "dim" for span in row.label.spans)
            return
        await app.show_recent(source)
        await pilot.pause()
        await pilot.press("space", "down", "space")
        screen = current_screen(app)
        assert isinstance(screen, RecentCommits)
        selected = screen.selected()
        assert len(selected) == 2
        if screen_id == "S05-cherry":
            state = await Sequencer(repo).start(OperationPlan("cherry-pick", source, main, selected, "direct"))
            app.operation = state
            app.push_screen(Progress(state, selected, auto_run=False))
        elif screen_id.startswith("S21"):
            await repo.git.run("config", "gait.editor.kind", "detached")
            await repo.git.run("update-ref", "refs/remotes/origin/polls", source.sha)
            monkeypatch.delenv("VISUAL", raising=False)
            monkeypatch.setenv("EDITOR", "/usr/bin/true")
            await pilot.press("R")
            watch = current_screen(app)
            assert isinstance(watch, EditorWatch)
            if watch.job.scratch:
                request.addfinalizer(watch.job.scratch.close)
            if screen_id == "S21-file":
                await pilot.press("v")
                assert isinstance(current_screen(app), EditorPreview)
                return
            path: Path = watch.job.path
            content = path.read_text(encoding="utf-8")
            path.write_text(content.replace("Document polls", "Document the poll flow"), encoding="utf-8")
            await pilot.press("enter")
            review = current_screen(app)
            assert isinstance(review, RenameReview)
            assert len(review.changes) == 1
            if screen_id == "S21-confirm":
                await pilot.press("enter")
                assert isinstance(current_screen(app), ConfirmDialog)
        elif screen_id.startswith("S22"):
            await pilot.press("O" if "a" in screen_id.removeprefix("S22").split("-")[0] else "P")
            dialog = current_screen(app)
            assert isinstance(dialog, CherryDialog)
            if screen_id in {"S22-target", "S22a-branch"}:
                dialog.listing.go(next(index for index, row in enumerate(dialog.listing.rows) if row.key == "branch"))
                await pilot.press("enter")
                assert isinstance(current_screen(app), PickerDialog)

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)
