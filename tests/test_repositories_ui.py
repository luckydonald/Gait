"""Exercise the repository pane, its read-only previews, and switching."""

import asyncio
from pathlib import Path

import pytest
from textual.pilot import Pilot

from gait.core.git.repo import Repository
from gait.core.paseo import Paseo, PaseoOverview, Project
from gait.core.repositories import read_repository_history, remember_repository, repository_history_path
from gait.core.state import OperationState, StateStore, UiState
from gait.ui.app import GaitApp
from gait.ui.dialogs.path_picker import PathPicker
from gait.ui.screens.dashboard import OPEN_REPOSITORY_PATH, REPOSITORY_PREVIEW, Dashboard
from gait.ui.screens.repository_view import RepositoryView, load_repository_view
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner, TitleBar
from tests.fixtures.demo_repo import DemoRepo, commit, git
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare


def make_repository(demo: DemoRepo, name: str) -> Path:
    root = demo.main.parent / name
    root.mkdir()
    git(root, demo.env, "init", f"--initial-branch={name}")
    commit(root, demo.env, f"Initial {name}", {"README.md": f"# {name}\n"})
    return root


async def wait_for_preview(app: GaitApp, pilot: Pilot[None]) -> None:
    for worker in tuple(app.workers):
        if worker.group == REPOSITORY_PREVIEW:
            await worker.wait()
    await pilot.pause()


async def show_repositories(app: GaitApp, pilot: Pilot[None], key: str = "left") -> Dashboard:
    await pilot.press(key)
    dashboard = current_screen(app)
    assert isinstance(dashboard, Dashboard)
    # Listing the repositories runs Git, which can outlast the key press on a busy machine.
    async with asyncio.timeout(8):
        while dashboard.focus_level != 0:
            await pilot.pause(0.05)
    return dashboard


async def test_repository_sources_and_read_only_preview(stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    history = make_repository(stable_ui, "history-repo")
    target = make_repository(stable_ui, "target-repo")
    project = make_repository(stable_ui, "project-repo")
    outside = stable_ui.main.parent / "non-git"
    outside.mkdir()
    alias = stable_ui.main.parent / "target-alias"
    alias.symlink_to(target, target_is_directory=True)
    missing = stable_ui.main.parent / "missing"
    for path in (history, outside, missing):
        remember_repository(path)

    paseo_calls: list[Path] = []

    def find(name: str) -> str | None:
        return "/usr/local/bin/paseo" if name == "paseo" else None

    async def overview(client: Paseo) -> PaseoOverview:
        paseo_calls.append(client.cwd)
        return PaseoOverview((), (), (
            Project.model_validate({"projectId": "project", "path": project}),
            Project.model_validate({"projectId": "duplicate", "path": alias}),
            Project.model_validate({"projectId": "non-git", "path": outside}),
        ))

    monkeypatch.setattr("gait.core.paseo.which", find)
    monkeypatch.setattr(Paseo, "overview", overview)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        app.ui_state.recent_repositories = [target, alias, stable_ui.feature]
        await pilot.press("down")
        dashboard = await show_repositories(app, pilot, "escape")
        await wait_for_preview(app, pilot)
        assert dashboard.visible_levels == (0, 1)
        assert dashboard.selected_repository_path == stable_ui.main
        assert dashboard.repositories.selected and "(open)" in dashboard.repositories.selected.label.plain
        assert [row.key for row in dashboard.repositories.rows] == [
            str(stable_ui.main), str(history), str(target), str(project), OPEN_REPOSITORY_PATH,
        ]
        assert dashboard.repository_preview.selected and dashboard.repository_preview.selected.key == str(stable_ui.main)
        assert dashboard.branches.saved.selection == str(stable_ui.feature)
        assert dashboard.repository_preview.saved is not dashboard.branches.saved
        assert not dashboard.repository_preview.active
        labels = dashboard.query_one(KeyFooter).render().plain
        assert all(label not in labels for label in ("F11", "rebase", "merge", "fetch", "pull", "base/base", "w)"))
        await pilot.press("left", "escape", "r", "w", "f11", "down", "down", "down")
        await wait_for_preview(app, pilot)
        assert current_screen(app) is dashboard
        assert dashboard.focus_level == 0 and dashboard.selected_repository_path == project
        assert [row.label.plain.strip().split()[0] for row in dashboard.repository_preview.rows] == ["project-repo"]
        assert paseo_calls == [stable_ui.main]
        assert dashboard.branches.saved.selection == str(stable_ui.feature)

        await pilot.press("home", "right")
        assert current_screen(app) is dashboard and dashboard.visible_levels == (1, 2)
        assert dashboard.branches.saved.selection == str(stable_ui.feature)


async def test_older_preview_cannot_overwrite_a_newer_selection(
    stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch,
) -> None:
    slow = make_repository(stable_ui, "slow-preview")
    fast = make_repository(stable_ui, "fast-preview")
    remember_repository(fast)
    remember_repository(slow)
    started, cancelled, release, finished = (asyncio.Event() for _ in range(4))

    async def delayed(repo: Repository, *, preview_from: RepositoryView | None = None) -> RepositoryView:
        assert preview_from is not None
        view = await load_repository_view(repo, preview_from=preview_from)
        if repo.root == slow:
            started.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                cancelled.set()
                await release.wait()
            finished.set()
        return view

    monkeypatch.setattr("gait.ui.screens.dashboard.load_repository_view", delayed)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        dashboard = await show_repositories(app, pilot)
        await pilot.press("down")
        await asyncio.wait_for(started.wait(), 3)
        await pilot.press("down")
        await asyncio.wait_for(cancelled.wait(), 3)
        try:
            for worker in tuple(app.workers):
                if worker.group == REPOSITORY_PREVIEW and not worker.is_cancelled:
                    await worker.wait()
            assert dashboard.selected_repository_path == fast
            assert dashboard.repository_preview.selected and dashboard.repository_preview.selected.key == str(fast)
        finally:
            release.set()
        await asyncio.wait_for(finished.wait(), 3)
        await pilot.pause()
        assert dashboard.repository_preview.selected and dashboard.repository_preview.selected.key == str(fast)


async def test_switching_replaces_dashboard_and_preserves_each_repositories_state(stable_ui: DemoRepo) -> None:
    target = make_repository(stable_ui, "switch-target")
    branch = "target-side"
    git(target, stable_ui.env, "branch", branch)
    remember_repository(target)
    repo = await Repository.open(target)
    store = StateStore(repo)
    target_ui = UiState(conflict_mode="continue")
    target_ui.screen("S01").selection = f"refs/heads/{branch}"
    store.save_ui(target_ui)
    operation = OperationState(kind="rebase", worktree=target, branch=branch, destination=target.name, phase="paused")
    store.save_operation(operation)

    app = GaitApp(stable_ui.feature)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("down")
        source = await show_repositories(app, pilot)
        old_store, old_ui, old_repo = app.store, app.ui_state, app.view.repo
        assert old_store is not None and source.branches.saved.selection == str(stable_ui.feature)
        app.transfer_origin = old_repo
        assert read_repository_history()[0] == stable_ui.main
        await pilot.press("down", "enter")
        switched = current_screen(app)
        assert isinstance(switched, Dashboard) and switched is not source and switched.focus_level == 1
        assert source not in app.screen_stack
        assert app.checkout == target and app.view.repo == repo and app.store is not old_store
        assert app.operation == operation and app.transfer_origin is None
        assert app.ui_state is not old_ui and app.ui_state.conflict_mode == "continue"
        assert switched.branches.saved is app.ui_state.screen("S01")
        assert switched.branches.saved.selection == f"refs/heads/{branch}"
        assert old_store.load_ui().screen("S01").selection == str(stable_ui.feature)
        assert read_repository_history() == [target, stable_ui.main]
        assert target.name in switched.query_one(TitleBar).render().plain

        await show_repositories(app, pilot)
        await pilot.press("down", "right")
        returned = current_screen(app)
        assert isinstance(returned, Dashboard) and returned is not switched and returned is not source
        assert returned.focus_level == 1 and app.checkout == stable_ui.main and app.operation is None
        assert returned.branches.saved.selection == str(stable_ui.feature)
        assert app.ui_state.conflict_mode == "direct"
        assert read_repository_history() == [stable_ui.main, target]


@pytest.mark.parametrize("kind", ["url", "non-git", "missing", "bad-state"])
async def test_invalid_open_path_keeps_original_repository(stable_ui: DemoRepo, kind: str) -> None:
    target = stable_ui.main.parent / "non-git"
    value = str(target)
    if kind == "url":
        value = "https://example.invalid/repository.git"
    elif kind == "non-git":
        target.mkdir()
    elif kind == "bad-state":
        target = make_repository(stable_ui, "malformed-state")
        store = StateStore(await Repository.open(target))
        store.directory.mkdir()
        store.ui_path.write_text("not JSON")
        value = str(target)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        dashboard = await show_repositories(app, pilot)
        state = app.view, app.store, app.ui_state, app.operation
        await pilot.press("end", "right")
        picker = current_screen(app)
        assert isinstance(picker, PathPicker)
        picker.field.value = value
        await pilot.press("shift+enter")
        assert current_screen(app) is dashboard
        assert dashboard.focus_level == 0
        assert (app.view, app.store, app.ui_state, app.operation) == state
        reason = dashboard.query_one(ReasonBanner)
        assert reason.display and ("local Git repository" if kind == "url" else "repository at") in str(reason.content)
        assert read_repository_history() == [stable_ui.main]


async def test_open_path_adds_a_repository_and_narrow_right_opens_it(stable_ui: DemoRepo) -> None:
    target = make_repository(stable_ui, "new-repo")
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(39, 21)) as pilot:
        dashboard = await show_repositories(app, pilot, "escape")
        assert dashboard.visible_levels == (0,)
        assert dashboard.repositories.region.width == 39
        assert not dashboard.repository_preview.rows
        await pilot.resize_terminal(51, 21)
        await wait_for_preview(app, pilot)
        assert dashboard.visible_levels == (0, 1) and dashboard.repository_preview.rows
        await pilot.resize_terminal(39, 21)
        assert dashboard.visible_levels == (0,) and not dashboard.repository_preview.rows

        await pilot.press("end", "enter")
        picker = current_screen(app)
        assert isinstance(picker, PathPicker)
        await pilot.press("escape")
        assert current_screen(app) is dashboard and dashboard.focus_level == 0
        await pilot.press("right")
        picker = current_screen(app)
        assert isinstance(picker, PathPicker)
        picker.field.value = f"../{target.name}"
        await pilot.press("shift+enter")
        assert app.checkout == target
        switched = current_screen(app)
        assert isinstance(switched, Dashboard) and switched.visible_levels == (1,)
        assert read_repository_history() == [target, stable_ui.main]
        await show_repositories(app, pilot)
        await pilot.press("down", "right")
        assert app.checkout == stable_ui.main


async def test_unreadable_history_does_not_prevent_startup(stable_ui: DemoRepo) -> None:
    history = repository_history_path()
    history.mkdir(parents=True)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        dashboard = await show_repositories(app, pilot)
        assert dashboard.selected_repository_path == stable_ui.main
        assert len(dashboard.repositories.rows) == 2


@pytest.mark.parametrize("size", [(39, 21), (51, 21), (100, 30)])
def test_repository_snapshot(size: tuple[int, int], stable_ui: DemoRepo, snap_compare: SnapCompare) -> None:
    target = make_repository(stable_ui, "preview-app")
    git(target, stable_ui.env, "branch", "feature/reports")
    remember_repository(target)
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        await show_repositories(app, pilot)
        await pilot.press("down")
        await wait_for_preview(app, pilot)

    assert snap_compare(app, terminal_size=size, run_before=drive)
