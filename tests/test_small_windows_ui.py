"""Keep selections, details, and messages visible on short terminals."""

import pytest
from textual.geometry import Region
from textual.pilot import Pilot
from textual.visual import visualize
from textual.widget import Widget
from textual.widgets import Static

from gait.core.git.repo import Repository
from gait.core.state import OperationState
from gait.ui.app import GaitApp
from gait.ui.dialogs.actions import ActionMenu
from gait.ui.dialogs.base_direction import BaseDirectionDialog
from gait.ui.dialogs.cherry import CherryDialog
from gait.ui.dialogs.path_picker import PathPicker
from gait.ui.dialogs.resume import ResumeDialog
from gait.ui.screens.remotes import Remotes
from gait.ui.screens.worktrees import Worktrees
from gait.ui.widgets.chrome import KeyFooter
from gait.ui.widgets.fitted_pane import FittedPane
from gait.ui.widgets.select_list import SelectList
from tests.fixtures.demo_repo import DemoRepo, git
from tests.test_navigation import install_mock_paseo
from tests.test_navigation import stable_ui as stable_ui


def assert_inside(region: Region, container: Region) -> None:
    assert region.height > 0
    assert region.intersection(container) == region


def assert_widget_visible(widget: Widget) -> None:
    assert isinstance(widget.parent, Widget)
    assert_inside(widget.region, widget.parent.content_region)


def assert_selected_row_visible(listing: SelectList) -> None:
    assert_widget_visible(listing)
    content = listing.query_one(Static)
    viewport = listing.scrollable_content_region
    assert listing.selected is not None
    rules = content.styles.get_rules()
    heights = [
        visualize(content, listing.row_text(row)).get_height(rules, content.content_region.width)
        for row in listing.rows[:listing.selected_index + 1]
    ]
    selected = Region(viewport.x, content.region.y + sum(heights[:-1]), viewport.width, heights[-1])
    assert_inside(selected, viewport)


def add_worktrees(demo: DemoRepo, count: int) -> None:
    for index in range(count):
        name = f"checkout-{index:02}"
        git(demo.main, demo.env, "worktree", "add", "-b", name, str(demo.main.parent / name))


def assert_worktree_details_visible(screen: Worktrees) -> None:
    assert_widget_visible(screen.query_one(FittedPane))
    details = screen.query_one("#worktree-details", Static)
    assert_widget_visible(details)
    assert details.region.y == screen.listing.region.bottom + details.styles.margin.top


async def settle_details(app: GaitApp, pilot: Pilot[None]) -> None:
    for worker in app.workers:
        if worker.group == "worktree-details":
            await worker.wait()
    await pilot.pause()


@pytest.mark.parametrize("height", [30, 20, 12])
async def test_worktrees_keep_edge_selections_and_details_visible(stable_ui: DemoRepo, height: int) -> None:
    add_worktrees(stable_ui, 20)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, height)) as pilot:
        await pilot.press("w")
        screen = app.screen
        assert isinstance(screen, Worktrees)
        assert len(screen.listing.rows) == 22
        for key, index in (("end", 21), ("home", 0)):
            await pilot.press(key)
            await settle_details(app, pilot)
            assert screen.listing.selected_index == index
            assert_selected_row_visible(screen.listing)
            assert_worktree_details_visible(screen)


async def test_worktrees_keep_notice_visible_with_few_rows(stable_ui: DemoRepo) -> None:
    add_worktrees(stable_ui, 3)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 12)) as pilot:
        await pilot.press("w")
        screen = app.screen
        assert isinstance(screen, Worktrees)
        assert_worktree_details_visible(screen)
        notice = screen.query_one(".dim", Static)
        assert_widget_visible(notice)
        assert notice.region.y == screen.query_one("#worktree-details").region.bottom


async def test_worktrees_refit_after_resize_and_selection(stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    add_worktrees(stable_ui, 20)
    install_mock_paseo(stable_ui, monkeypatch)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("w", "end")
        await settle_details(app, pilot)
        screen = app.screen
        assert isinstance(screen, Worktrees)
        selected = screen.listing.selected
        assert selected is not None
        assert_selected_row_visible(screen.listing)

        await pilot.resize_terminal(100, 12)
        await pilot.pause()
        assert screen.listing.selected == selected
        assert_selected_row_visible(screen.listing)
        assert_worktree_details_visible(screen)
        details = screen.query_one("#worktree-details", Static)
        shorter_details = details.region.height
        taller_list = screen.listing.region.height

        await pilot.press("home")
        await settle_details(app, pilot)
        assert details.region.height > shorter_details
        assert screen.listing.region.height < taller_list
        assert_selected_row_visible(screen.listing)
        assert_worktree_details_visible(screen)


@pytest.mark.parametrize("height", [30, 20, 12])
async def test_path_picker_keeps_selection_and_validation_visible(stable_ui: DemoRepo, height: int) -> None:
    suggestions = stable_ui.main.parent / "suggestions"
    suggestions.mkdir()
    for index in range(20):
        (suggestions / f"directory-{index:02}").mkdir()
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, height)) as pilot:
        dialog = PathPicker(suggestions)
        await app.push_screen(dialog)
        await pilot.press("shift+enter", *(["down"] * 19))
        assert dialog.listing.selected_index == 19
        assert_selected_row_visible(dialog.listing)
        assert_widget_visible(dialog.field)
        message = dialog.query_one("#path-message", Static)
        assert message.content == "Enter a repository path or URL."
        assert_widget_visible(message)
        assert dialog.field.region.bottom <= dialog.listing.region.y
        assert dialog.listing.region.bottom <= message.region.y


@pytest.mark.parametrize(("height", "count"), [(30, 30), (20, 30), (12, 30), (12, 4)])
async def test_cherry_picker_keeps_selection_and_error_visible(stable_ui: DemoRepo, height: int, count: int) -> None:
    for index in range(count - 4):
        git(stable_ui.feature, stable_ui.env, "commit", "--allow-empty", "-m", f"Extra commit {index}")
    repo = await Repository.open(stable_ui.feature)
    source = next(branch for branch in await repo.branches() if branch.name == "feature/polls")
    commits = tuple(await repo.log(source.ref, count))
    assert len(commits) == count
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, height)) as pilot:
        dialog = CherryDialog(repo, source, commits, [source], [], "deploy4", cross_repo=False)
        await app.push_screen(dialog)
        await pilot.press("enter")
        assert dialog.listing.selected_index == len(dialog.listing.rows) - 1
        assert_selected_row_visible(dialog.listing)
        message = dialog.query_one("#cherry-message", Static)
        assert "Choose a target repository and branch." in str(message.content)
        assert_widget_visible(message)
        assert dialog.listing.region.bottom <= message.region.y


async def test_resume_dialog_keeps_every_choice_visible(stable_ui: DemoRepo) -> None:
    for index in range(12):
        (stable_ui.feature / f"changed-since-the-operation-paused-{index:02}.txt").touch()
    state = OperationState(
        kind="rebase", worktree=stable_ui.feature, branch="feature/polls", destination="deploy4",
        paused_at="2025-11-27T12:00:00Z",
    )
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 12)) as pilot:
        await app.show_resume_prompt(state)
        await pilot.pause()
        dialog = app.screen
        assert isinstance(dialog, ResumeDialog)
        assert len(dialog.changed) == 12
        for index in range(4):
            assert dialog.listing.selected_index == index
            assert_selected_row_visible(dialog.listing)
            await pilot.press("down")


async def test_base_direction_keeps_both_choices_visible(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 10)) as pilot:
        await pilot.press("b")
        dialog = app.screen
        assert isinstance(dialog, BaseDirectionDialog)
        listing = dialog.query_one(SelectList)
        for choice in ("merge", "rebase"):
            assert listing.selected is not None and listing.selected.key == choice
            assert_selected_row_visible(listing)
            await pilot.press("down")


@pytest.mark.parametrize("size", [(39, 21), (39, 12), (100, 12)])
async def test_action_menu_keeps_choices_and_footer_visible(stable_ui: DemoRepo, size: tuple[int, int]) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=size) as pilot:
        if size == (39, 12):
            app.operation = OperationState(
                kind="rebase", worktree=stable_ui.feature, branch="feature/polls", destination="deploy4", phase="paused",
            )
        await pilot.press("end", "a")
        dialog = app.screen
        assert isinstance(dialog, ActionMenu)
        footer = dialog.query_one(KeyFooter)
        assert_inside(footer.region, dialog.content_region)
        assert "esc/a) close" in footer.render().plain
        for index in range(len(dialog.listing.rows)):
            assert dialog.listing.selected_index == index
            assert_selected_row_visible(dialog.listing)
            assert dialog.listing.region.bottom <= footer.region.y
            await pilot.press("down")
        if app.active_operation:
            assert dialog.listing.selected and dialog.listing.selected.label.plain.strip() == "A) abort"
            await pilot.press("up", "up")
        assert dialog.listing.selected and dialog.listing.selected.label.plain.strip() == "o) remotes"
        await pilot.press("enter")
        assert isinstance(app.screen, Remotes)
