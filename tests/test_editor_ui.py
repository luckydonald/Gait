"""Editors opened through the resolver and preview."""

from contextlib import nullcontext
from pathlib import Path

import pytest
from textual.pilot import Pilot

from gait.core.editing.editor import Editor
from gait.ui.app import GaitApp
from gait.ui.screens.editor import EditorPreview, EditorWatch
from gait.ui.screens.hunks import HunkView
from tests.fixtures.demo_repo import DemoRepo
from tests.test_conflict_ui import session_for, wait_for_overview
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare


async def resolver(demo: DemoRepo, monkeypatch: pytest.MonkeyPatch, *, merge: bool = False) -> None:
    session = await session_for(demo, "S06-merge" if merge else "S06")
    await session.repo.git.run("config", "gait.editor.kind", "detached")
    monkeypatch.delenv("VISUAL", raising=False)
    monkeypatch.setenv("EDITOR", "/usr/bin/true")


def resolved_excerpt(watch: EditorWatch) -> None:
    path = watch.job.path
    original = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join([original[0], "def prompt():\n    return 'edited'\n", original[-1]]), encoding="utf-8")


async def test_detached_excerpt_stages_edit_and_reloads_view(stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    await resolver(stable_ui, monkeypatch)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("c")
        await wait_for_overview(app, pilot)
        await pilot.press("enter", "enter", "e")
        watch = current_screen(app)
        assert isinstance(watch, EditorWatch)
        resolved_excerpt(watch)
        await pilot.press("enter")
        view = current_screen(app)
        assert isinstance(view, HunkView)
        assert not view.file.unmerged
        assert view.file.record.current.whole == "edited"
        assert not watch.job.path.exists()


async def test_terminal_preview_applies_edited_message(stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    app = GaitApp(stable_ui.main)
    monkeypatch.delenv("VISUAL", raising=False)
    monkeypatch.setenv("EDITOR", "/usr/bin/nano")

    def suspend(self: GaitApp) -> nullcontext[None]:
        return nullcontext()

    def terminal(editor: Editor, path: Path, cwd: Path) -> int:
        content = path.read_text(encoding="utf-8")
        path.write_text(content.replace("\nAdd poll types\n", "\nNew message from terminal editor\n"), encoding="utf-8")
        return 0

    monkeypatch.setattr(GaitApp, "suspend", suspend)
    monkeypatch.setattr("gait.ui.editing.run_terminal", terminal)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("r", "s", "enter")
        from gait.ui.screens.preview import OperationPreview

        screen = current_screen(app)
        assert isinstance(screen, OperationPreview)
        assert any(edit.message == "New message from terminal editor" for edit in screen.edits.values())


@pytest.mark.parametrize("screen_id", ["S12", "S12-discard", "S12-message", "S12a", "S13", "S13-merge", "S14"])
def test_editor_snapshot(
    screen_id: str, stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch, snap_compare: SnapCompare, request: pytest.FixtureRequest,
) -> None:
    app = GaitApp(stable_ui.main)

    def tempdir(*, prefix: str) -> str:
        path = stable_ui.main.parent / (prefix + "fixture")
        path.mkdir()
        return str(path)

    def pid() -> int:
        return 4711

    monkeypatch.setattr("gait.core.editing.excerpt.mkdtemp", tempdir)
    monkeypatch.setattr("gait.core.editing.excerpt.getpid", pid)

    async def drive(pilot: Pilot[None]) -> None:
        await resolver(stable_ui, monkeypatch, merge=screen_id == "S13-merge")
        app.operation = app.store.load_operation() if app.store else None
        state = app.operation
        assert state is not None
        await app.open_conflict(state)
        if screen_id in {"S12", "S12-discard", "S12a"}:
            await pilot.press("enter", "enter", "e")
        else:
            await pilot.press("e")
        watch = current_screen(app)
        assert isinstance(watch, EditorWatch)
        if watch.job.scratch:
            request.addfinalizer(watch.job.scratch.close)
        if screen_id == "S12-discard":
            await pilot.press("x")
        elif screen_id in {"S12a", "S13", "S13-merge"}:
            await pilot.press("v")
            assert isinstance(current_screen(app), EditorPreview)
        elif screen_id == "S14":
            watch.job.path.write_text(
                watch.job.path.read_text(encoding="utf-8").replace("Update poll text", "Update poll text after review"),
                encoding="utf-8",
            )
            await pilot.press("enter")
            await wait_for_overview(app, pilot)

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)
