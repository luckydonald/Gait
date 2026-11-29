"""Navigate and switch layouts without losing the selected commit or file."""

from pathlib import Path

import pytest
from rich.syntax import Syntax
from textual.pilot import Pilot
from textual.widgets import Input, Static

from gait.core.git.details import CommitDetails, commit_details, commit_patch
from gait.core.git.repo import Commit, Repository
from gait.ui.app import GaitApp
from gait.ui.dialogs.help import HelpDialog
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.history import CommitFiles, CommitList, CommitReview, PatchView
from gait.ui.screens.recent import RecentCommits
from gait.ui.screens.worktrees import Worktrees
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner
from tests.fixtures.demo_repo import DemoRepo, commit, git
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare


async def split_commit(pilot: Pilot[None], level: int, *, earlier: bool = True) -> Dashboard:
    await pilot.pause()
    dashboard = pilot.app.screen
    assert isinstance(dashboard, Dashboard)
    await pilot.press("right")
    if earlier:
        await pilot.press("down")
    if level > 2:
        await pilot.press(*(["right"] * (level - 2)))
    assert dashboard.focus_level == level
    return dashboard


def footer(screen: Dashboard | CommitList | CommitReview | CommitFiles | PatchView | Worktrees) -> str:
    return screen.query_one(KeyFooter).render().plain


@pytest.mark.parametrize("size", [(51, 21), (100, 30)])
async def test_split_window_follows_selection_and_marks_focus(stable_ui: DemoRepo, size: tuple[int, int]) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=size) as pilot:
        await pilot.pause()
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        assert dashboard.visible_levels == (1, 2)
        assert "←→) navigate panes" in footer(dashboard)
        assert "F11) single pane view" in footer(dashboard)
        row = dashboard.commit_list.selected
        assert row and dashboard.commit_list.row_text(row).plain.startswith(" • ")
        assert any(span.style == "on #444444" for span in dashboard.commit_list.row_text(row).spans)
        await pilot.press("left", "escape", "down")
        assert dashboard.focus_level == 1
        assert dashboard.selected_commit and dashboard.selected_commit.sha == stable_ui.branch_tip
        await pilot.press("home", "tab", "down")
        assert dashboard.visible_levels == (2, 3)
        row = dashboard.commit_list.selected
        assert row and any(span.style == "on #005f87" for span in dashboard.commit_list.row_text(row).spans)
        assert dashboard.details and dashboard.details.commit.subject == "Fix poll wording"
        assert not dashboard.details_pane.has_class("drill-focused")
        await pilot.press("tab")
        assert dashboard.visible_levels == (3, 4)
        assert dashboard.details_pane.has_class("drill-focused")
        assert "d) whole diff" in footer(dashboard)
        assert "r) rebase" not in footer(dashboard)
        await pilot.press("r", "w")
        assert current_screen(app) is dashboard
        await pilot.press("c")
        assert dashboard.query_one(ReasonBanner).display
        await pilot.press("tab")
        assert dashboard.visible_levels == (4, 5)
        assert dashboard.selected_path == Path("bot/polls.py")
        assert "Cast your vote" in dashboard.patch
        await pilot.press("end")
        assert dashboard.selected_path == Path("tests/test_polls.py")
        assert "test_prompt" in dashboard.patch
        await pilot.press("tab", "right")
        assert dashboard.focus_level == 5 and dashboard.visible_levels == (4, 5)
        assert dashboard.diff_pane.has_class("drill-focused")
        assert "h) syntax" in footer(dashboard)
        await pilot.press("h")
        assert not dashboard.syntax
        assert not isinstance(dashboard.diff_pane.query_one(".drill-content", Static).content, Syntax)
        await pilot.press("shift+tab", "escape", "left")
        assert dashboard.focus_level == 2 and dashboard.visible_levels == (2, 3)
        await pilot.press("home", "right")
        assert dashboard.selected_path == Path("bot/start.py")


@pytest.mark.parametrize(
    ("level", "screen_type"), [(1, CommitList), (2, CommitList), (3, CommitReview), (4, CommitFiles), (5, PatchView)],
)
async def test_enter_opens_the_focused_view(
    stable_ui: DemoRepo, level: int, screen_type: type[CommitList | CommitReview | CommitFiles | PatchView],
) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        if level > 1:
            await split_commit(pilot, level)
        if level == 4:
            await pilot.press("end")
            browser = app.ui_state.screen(CommitFiles.screen_id)
            browser.browser_mode, browser.filter, browser.directory = "main checkout", "stale", "bot"
        await pilot.press("enter")
        screen = current_screen(app)
        assert isinstance(screen, screen_type)
        if isinstance(screen, CommitFiles):
            assert screen.mode == "diff" and not screen.saved.filter and not screen.saved.directory
            assert screen.chosen and screen.chosen.path == Path("tests/test_polls.py")
        await pilot.press("escape")
        assert current_screen(app) is dashboard
        assert dashboard.focus_level == level


@pytest.mark.parametrize(
    ("level", "screen_type"), [(1, Worktrees), (2, CommitList), (3, CommitReview), (4, CommitFiles), (5, PatchView)],
)
async def test_f11_preserves_position_both_ways(
    stable_ui: DemoRepo, level: int, screen_type: type[Worktrees | CommitList | CommitReview | CommitFiles | PatchView],
) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        if level > 1:
            await split_commit(pilot, level)
        else:
            await pilot.press("down")
        selected = dashboard.branches.saved.selection
        chosen = dashboard.selected_commit
        path = dashboard.selected_path
        await pilot.press("f11")
        screen = current_screen(app)
        assert isinstance(screen, screen_type)
        assert "F11) split view" in footer(screen)
        if isinstance(screen, Worktrees):
            assert screen.saved.selection == selected
            await pilot.press("home")
            selected = screen.saved.selection
        await pilot.press("f11")
        assert current_screen(app) is dashboard
        assert dashboard.focus_level == level
        assert dashboard.branches.saved.selection == selected
        if level > 1:
            assert dashboard.selected_commit == chosen
        if level > 3:
            assert dashboard.selected_path == path


async def test_f11_from_other_history_chains_and_whole_diff(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("w", "down", "enter", "right")
        review = current_screen(app)
        assert isinstance(review, CommitReview)
        sha = review.details.commit.sha
        await pilot.press("d")
        patch = current_screen(app)
        assert isinstance(patch, PatchView) and patch.file_path is None
        await pilot.press("f11")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard) and dashboard.focus_level == 3
        assert dashboard.selected_commit and dashboard.selected_commit.sha == sha
        assert dashboard.selected_checkout and dashboard.selected_checkout.name == "feature/polls"


async def test_recent_history_keeps_commit_older_than_dashboard_range(stable_ui: DemoRepo) -> None:
    for number in range(31):
        git(stable_ui.main, stable_ui.env, "commit", "--allow-empty", "-m", f"History {number:02}")
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("l")
        recent = current_screen(app)
        assert isinstance(recent, RecentCommits)
        assert "collapse/expand merge" in recent.query_one(KeyFooter).render().plain
        await pilot.press("end", "enter", "f11")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard) and dashboard.focus_level == 3
        assert dashboard.selected_commit and dashboard.selected_commit.sha == recent.commits[-1].sha
        assert dashboard.commits == recent.commits
        await pilot.press("question_mark", "escape")
        assert dashboard.commits == recent.commits
        await pilot.press("left", "left", "down", "up")
        assert dashboard.pinned_checkout is None
        assert len(dashboard.commits) == 30


async def test_f11_from_tree_selects_first_changed_file(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await split_commit(pilot, 4)
        await pilot.press("enter", "tab", "home")
        files = current_screen(app)
        assert isinstance(files, CommitFiles) and files.tree_mode
        assert files.chosen and not files.chosen.directory
        assert files.chosen.path not in {change.path for change in files.review.files}
        await pilot.press("f11")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard) and dashboard.focus_level == 4
        assert dashboard.selected_path == Path("bot/polls.py")


async def test_arrows_edit_the_filter_when_input_has_focus(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("enter", "slash", "p", "o", "l", "l", "left")
        history = current_screen(app)
        assert isinstance(history, CommitList)
        field = history.query_one(Input)
        assert field.has_focus and field.cursor_position == 3
        await pilot.press("right")
        assert current_screen(app) is history and field.cursor_position == 4
        await pilot.press("escape", "right", "right", "slash", "p", "o", "left")
        files = current_screen(app)
        assert isinstance(files, CommitFiles)
        field = files.query_one(Input)
        assert field.has_focus and field.cursor_position == 1
        await pilot.press("right")
        assert current_screen(app) is files and field.cursor_position == 2
        await pilot.press("escape", "left")
        assert isinstance(current_screen(app), CommitReview)


async def test_narrow_arrows_walk_forward_and_back(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(39, 21)) as pilot:
        await pilot.pause()
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        assert dashboard.visible_levels == (1,)
        assert dashboard.branches.region.width == 39
        assert not dashboard.commits
        await pilot.press("f11")
        assert current_screen(app) is dashboard
        for screen_type in (CommitList, CommitReview, CommitFiles, PatchView):
            await pilot.press("right")
            screen = current_screen(app)
            assert isinstance(screen, screen_type)
            assert "F11" not in footer(screen)
        await pilot.press("right")
        assert current_screen(app) is screen
        for screen_type in (CommitFiles, CommitReview, CommitList, Dashboard):
            await pilot.press("left")
            assert isinstance(current_screen(app), screen_type)


async def test_resize_rebuilds_the_narrow_chain_and_keeps_wide_screens(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(51, 21)) as pilot:
        dashboard = await split_commit(pilot, 5)
        await pilot.resize_terminal(39, 21)
        await pilot.pause()
        patch = current_screen(app)
        assert isinstance(patch, PatchView)
        assert patch.file_path == Path("bot/polls.py")
        await pilot.press("escape")
        assert isinstance(current_screen(app), CommitFiles)
        await pilot.press("right")
        await pilot.resize_terminal(51, 21)
        await pilot.pause()
        assert current_screen(app) is dashboard
        assert dashboard.focus_level == 5 and dashboard.selected_path == patch.file_path

        await pilot.press("enter")
        wide = current_screen(app)
        assert isinstance(wide, PatchView)
        await pilot.press("question_mark")
        assert isinstance(current_screen(app), HelpDialog)
        await pilot.resize_terminal(39, 21)
        await pilot.press("escape")
        assert current_screen(app) is wide and "F11" not in footer(wide)
        await pilot.resize_terminal(100, 30)
        assert current_screen(app) is wide
        await pilot.resize_terminal(39, 21)
        await pilot.press("escape")
        assert isinstance(current_screen(app), PatchView)
        assert current_screen(app) is not wide
        await pilot.press("escape", "escape", "escape", "escape")
        assert current_screen(app) is dashboard and dashboard.visible_levels == (1,)


async def test_resize_wide_under_help_returns_to_split_on_close(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(39, 21)) as pilot:
        await pilot.press("right", "right", "question_mark")
        modal = current_screen(app)
        assert isinstance(modal, HelpDialog)
        await pilot.resize_terminal(51, 21)
        assert current_screen(app) is modal
        await pilot.press("escape")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        assert dashboard.focus_level == 3


async def test_empty_commit_ends_on_details_with_parent_visible(stable_ui: DemoRepo) -> None:
    git(stable_ui.main, stable_ui.env, "commit", "--allow-empty", "-m", "Empty")
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(51, 21)) as pilot:
        dashboard = await split_commit(pilot, 3, earlier=False)
        assert dashboard.visible_levels == (2, 3)
        await pilot.press("right")
        assert dashboard.focus_level == 3
        await pilot.press("left")
        assert dashboard.focus_level == 2 and dashboard.visible_levels == (2, 3)


async def test_resume_drops_a_pin_when_the_checkout_head_changes(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        dashboard = await split_commit(pilot, 3)
        await pilot.press("f11", "f11")
        assert dashboard.pinned_checkout is not None
        await pilot.press("question_mark")
        head = commit(stable_ui.main, stable_ui.env, "External commit", {"outside.md": "New head\n"})
        await pilot.press("escape")
        assert current_screen(app) is dashboard
        assert dashboard.pinned_checkout is None
        assert dashboard.commits[0].sha == head


async def test_f11_stays_in_history_if_its_checkout_disappears(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("end", "enter")
        history = current_screen(app)
        assert isinstance(history, CommitList) and history.ref == "refs/remotes/base/base"
        git(stable_ui.main, stable_ui.env, "update-ref", "-d", history.ref)
        await pilot.press("f11")
        assert current_screen(app) is history
        assert "No checkout in the split view matches" in str(history.query_one(ReasonBanner).content)


async def test_previews_load_on_demand_and_retry_git_errors(
    stable_ui: DemoRepo, monkeypatch: pytest.MonkeyPatch,
) -> None:
    details_calls: list[str] = []
    patch_calls: list[Path | None] = []

    async def details(repo: Repository, selected: Commit) -> CommitDetails:
        details_calls.append(selected.sha)
        return await commit_details(repo, selected)

    async def patch(repo: Repository, sha: str, path: Path | None) -> str:
        patch_calls.append(path)
        if len(patch_calls) == 1:
            raise OSError("Git patch failed")
        return await commit_patch(repo, sha, path)

    monkeypatch.setattr("gait.ui.screens.dashboard.commit_details", details)
    monkeypatch.setattr("gait.ui.screens.dashboard.commit_patch", patch)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        assert not details_calls and not patch_calls
        await pilot.press("right", "right")
        assert details_calls == [stable_ui.main_tip] and not patch_calls
        await pilot.press("right")
        assert dashboard.focus_level == 4 and len(patch_calls) == 1
        assert "Git patch failed" in str(dashboard.query_one(ReasonBanner).content)
        await pilot.press("right", "right", "left", "left", "right")
        assert dashboard.focus_level == 4 and len(patch_calls) == 2
        assert details_calls == [stable_ui.main_tip]


async def test_commit_review_scroll_belongs_to_one_commit(stable_ui: DemoRepo) -> None:
    body = "".join(f"Line {line:03}\n" for line in range(70))
    for subject in ("Older", "Newer"):
        git(stable_ui.main, stable_ui.env, "commit", "--allow-empty", "-m", subject, "-m", body)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(51, 21)) as pilot:
        for keys, expected in ((("enter", "enter", "down"), 3), (("escape", "enter"), 3), (("escape", "down", "enter"), 0)):
            await pilot.press(*keys)
            await pilot.pause()
            review = current_screen(app)
            assert isinstance(review, CommitReview)
            assert review.viewport.scroll_y == expected


async def test_text_panes_scroll_by_lines_pages_and_edges(stable_ui: DemoRepo) -> None:
    contents = "".join(f"Line {line:03} {'x' * 65}\n" for line in range(70))
    tip = commit(stable_ui.main, stable_ui.env, "Add a long patch", {"notes/long.md": contents})
    git(stable_ui.main, stable_ui.env, "commit", "--amend", "-m", "Add a long patch", "-m", contents)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(51, 21)) as pilot:
        dashboard = await split_commit(pilot, 3, earlier=False)
        assert dashboard.selected_commit and dashboard.selected_commit.sha != tip
        viewport = dashboard.details_pane.viewport
        await pilot.press("down")
        assert viewport.scroll_y == 3
        await pilot.press("pagedown")
        assert viewport.scroll_y > 3
        await pilot.press("end")
        assert viewport.scroll_y == viewport.max_scroll_y
        await pilot.press("home", "enter", "down")
        review = current_screen(app)
        assert isinstance(review, CommitReview) and review.viewport.scroll_y == 3
        await pilot.press("escape", "right", "right", "down")
        viewport = dashboard.diff_pane.viewport
        assert viewport.scroll_y == 3
        await pilot.press("end")
        assert viewport.scroll_y == viewport.max_scroll_y
        await pilot.press("home")
        assert viewport.scroll_y == 0


@pytest.mark.parametrize("level", [3, 4, 5, 1])
def test_drill_snapshot(level: int, stable_ui: DemoRepo, snap_compare: SnapCompare) -> None:
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        if level > 1:
            await split_commit(pilot, level)
        await pilot.pause()

    size = (39, 21) if level == 1 else (100, 30)
    assert snap_compare(app, terminal_size=size, run_before=drive)
