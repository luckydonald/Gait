"""Exercise the dashboard, Git history and modal shortcuts."""

from pathlib import Path
from subprocess import CalledProcessError

import pytest
from textual.pilot import Pilot
from textual.screen import Screen
from textual.widgets import Static

from gait.core.git.repo import Repository
from gait.core.paseo import Agent, Paseo, PaseoOverview, Workspace
from gait.core.state import OperationState, StateStore
from gait.ui.app import GaitApp
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.dialogs.help import HelpDialog
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.history import CommitFiles, CommitList, CommitReview, PatchView
from gait.ui.screens.worktrees import Worktrees
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner
from gait.ui.widgets.select_list import SelectList
from tests.fixtures.demo_repo import DemoRepo, git
from tests.test_skeleton import SnapCompare


def current_screen(app: GaitApp) -> Screen[object]:
    return app.screen

@pytest.fixture
def stable_ui(isolated_demo: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> DemoRepo:
    monkeypatch.setenv("HOME", str(isolated_demo.main.parent))
    monkeypatch.delenv("NO_COLOR", raising=False)
    def missing(name: str) -> None:
        return None

    monkeypatch.setattr("gait.core.paseo.which", missing)
    return isolated_demo


async def test_dashboard_history_and_restore(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        dashboard = app.screen
        assert isinstance(dashboard, Dashboard)
        await pilot.press("right", "down")
        commit = dashboard.listing.selected
        assert commit is not None
        await pilot.press("enter")
        assert isinstance(app.screen, CommitList)
        assert app.screen.saved.selection == commit.key
        await pilot.press("enter")
        assert isinstance(app.screen, CommitReview)
        assert app.screen.details.commit.sha == commit.key
        await pilot.press("enter")
        assert isinstance(app.screen, CommitFiles)
        await pilot.press("enter")
        assert isinstance(app.screen, PatchView)
        assert "+    return 'Cast your vote'" in app.screen.patch
        await pilot.press("escape", "escape", "escape", "escape")
        assert app.screen is dashboard
        assert dashboard.saved.pane == "right"
        await pilot.press("w", "down")
        worktrees = current_screen(app)
        assert isinstance(worktrees, Worktrees)
        assert worktrees.chosen and worktrees.chosen.name == "feature/polls"
        await pilot.press("q")
    restarted = GaitApp(stable_ui.main)
    async with restarted.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert isinstance(restarted.screen, Dashboard)
        assert restarted.screen.saved.pane == "right"
        assert restarted.screen.listing.saved.selection == commit.key
        await pilot.press("w")
        assert isinstance(restarted.screen, Worktrees)
        assert restarted.screen.chosen and restarted.screen.chosen.name == "feature/polls"


async def test_dashboard_recent_commits_follow_selected_branch(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        dashboard = app.screen
        assert isinstance(dashboard, Dashboard)
        heading = dashboard.query_one("#dashboard-commit-heading", Static)
        commits = dashboard.query_one("#dashboard-commits", SelectList)
        assert commits.rows[0].key == stable_ui.main_tip
        assert all(any(span.style == "dim" for span in row.label.spans) for row in commits.rows)

        await pilot.press("end")
        assert str(heading.content).strip() == "Recent commits on base/base"
        assert commits.rows[0].key == git(stable_ui.main, stable_ui.env, "rev-parse", "base/base")
        assert not any(span.style == "dim" for span in commits.rows[0].label.spans)
        assert any(span.style == "dim" for span in commits.rows[1].label.spans)

        await pilot.press("home", "down")
        assert str(heading.content).strip() == "Recent commits on feature/polls"
        assert commits.rows[0].key == stable_ui.branch_tip
        assert stable_ui.main_tip not in {row.key for row in commits.rows}
        assert not any(span.style == "dim" for span in commits.rows[0].label.spans)

        await pilot.press("right", "down", "enter")
        history = current_screen(app)
        assert isinstance(history, CommitList)
        assert history.ref == "refs/heads/feature/polls"
        assert history.saved.selection == commits.rows[1].key
        await pilot.press("escape", "left", "up")
        assert str(heading.content).strip() == "Recent commits on deploy4"
        assert commits.selected and commits.selected.key == stable_ui.main_tip


async def test_filter_help_and_reason_lifetime(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, Dashboard)
        await pilot.press("c")
        banner = app.screen.query_one(ReasonBanner)
        assert banner.display
        assert "no Git operation" in str(banner.content)
        await pilot.press("down")
        assert not banner.display
        await pilot.press("question_mark")
        assert isinstance(app.screen, HelpDialog)
        assert app.screen.query_one(KeyFooter).render().plain.strip() == "esc) close"
        await pilot.press("escape", "enter", "slash", "z", "z", "enter")
        assert isinstance(app.screen, CommitList)
        assert app.screen.saved.filter == "zz"
        assert app.screen.listing.selected is None
        await pilot.press("enter")
        assert app.screen.query_one(ReasonBanner).display


async def test_adoption_banner_and_quit_confirmation(stable_ui: DemoRepo) -> None:
    repo = await Repository.open(stable_ui.feature)
    await repo.git.run("merge", "--no-commit", "deploy4", check=False)
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        dashboard = app.screen
        assert isinstance(dashboard, Dashboard)
        assert "git merge in progress" in str(dashboard.query_one("#resume-banner", Static).content)
        await pilot.press("q")
        assert isinstance(app.screen, ConfirmDialog)
        assert "⏎/␣) Cancel" in app.screen.query_one(KeyFooter).render().plain
        await pilot.press("enter")
        assert app.screen is dashboard
        await pilot.press("q", "tab")
        assert isinstance(app.screen, ConfirmDialog)
        assert app.screen.affirmative
        assert "⏎/␣) Quit" in app.screen.query_one(KeyFooter).render().plain
        await pilot.press("tab")
        assert not app.screen.affirmative
        await pilot.press("shift+tab")
        assert app.screen.affirmative
        await pilot.press("escape")
        assert app.screen is dashboard
        await pilot.press("q", "left", "space")
    assert app.return_code == 0


def open_mock_operation(demo: DemoRepo) -> None:
    git_dir = Path(git(demo.main, demo.env, "rev-parse", "--absolute-git-dir"))
    store = StateStore(Repository(demo.main, git_dir, git_dir))
    shas = git(demo.feature, demo.env, "rev-list", f"{demo.fork}..HEAD").splitlines()
    store.save_operation(OperationState(
        kind="rebase", worktree=demo.feature, branch="feature/polls", destination="deploy4", commits=shas,
        index=3, phase="paused",
    ))


@pytest.mark.parametrize(
    ("screen_id", "keys"),
    [
        ("S01", ()),
        ("S01-adopted", ()),
        ("S01a", ("enter",)),
        ("S01a-detail", ("enter", "enter")),
        ("S08-commit", ("enter", "enter", "enter")),
        ("S07", ("enter", "enter", "d")),
        ("S02", ("w", "down")),
        ("S02-no-paseo", ("w", "down")),
        ("S27", ("question_mark",)),
        ("S27-conflict", ("question_mark",)),
        ("S29", ()),
        ("S29-abort", ()),
    ],
)
def test_navigation_snapshot(
    screen_id: str, keys: tuple[str, ...], stable_ui: DemoRepo, snap_compare: SnapCompare, monkeypatch: pytest.MonkeyPatch,
) -> None:
    demo = stable_ui
    if screen_id in {"S01", "S27-conflict"}:
        open_mock_operation(demo)
    elif screen_id == "S01-adopted":
        with pytest.raises(CalledProcessError):
            git(demo.feature, demo.env, "rebase", "deploy4")
    if screen_id == "S02":
        install_mock_paseo(demo, monkeypatch)
    app = GaitApp(demo.main)

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.pause()
        if screen_id.startswith("S29"):
            app.push_screen(ConfirmDialog(
                "Abort rebase?",
                "feature/polls is reset to bak/feed42e1… .\n"
                "Manual resolutions so far are lost.",
                "Abort",
                destructive=True,
            ))
            await pilot.pause()
            if screen_id == "S29-abort":
                await pilot.press("left")
        elif keys:
            await pilot.press(*keys)
        await pilot.pause()

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)


def install_mock_paseo(demo: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    def find(name: str) -> str | None:
        return "/usr/local/bin/paseo" if name == "paseo" else None

    async def overview(self: Paseo) -> PaseoOverview:
        workspaces = tuple(
            Workspace.model_validate({"workspaceId": key, "cwd": path, "name": title, "project": "fixture"})
            for key, path, title in (
                ("root", demo.main, "DockerTgBot"),
                ("feature", demo.feature, "polls"),
                ("experiment", demo.main.parent / "experiment", "experiment (no wt)"),
            )
        )
        agents = tuple(
            Agent.model_validate({
                "id": name, "cwd": path, "name": name, "workspaceId": key, "status": status,
            })
            for name, path, key, status in (
                ("maintainer", demo.main, "root", "idle"),
                ("polls", demo.feature, "feature", "running"),
                ("tests", demo.feature, "feature", "running"),
            )
        )
        return PaseoOverview(workspaces, agents)

    monkeypatch.setattr("gait.core.paseo.which", find)
    monkeypatch.setattr(Paseo, "overview", overview)


async def test_dashboard_keeps_branch_selection_in_view(stable_ui: DemoRepo) -> None:
    for index in range(16):
        git(stable_ui.main, stable_ui.env, "branch", f"scroll/{index:02}")
    def assert_selection_visible(listing: SelectList) -> None:
        top = listing.scroll_offset.y
        height = listing.scrollable_content_region.height
        assert top <= listing.selected_index < top + height

    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 12)) as pilot:
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        listing = dashboard.listing

        for _ in range(13):
            await pilot.press("down")
            assert_selection_visible(listing)
        assert listing.scroll_offset.y > 0
        await pilot.press("end")
        assert_selection_visible(listing)
        await pilot.resize_terminal(100, 8)
        await pilot.pause()
        assert_selection_visible(listing)
        await pilot.press("pageup")
        assert_selection_visible(listing)
        await pilot.press("home")
        assert_selection_visible(listing)
        assert listing.scroll_offset.y == 0

    repo = await Repository.open(stable_ui.main)
    store = StateStore(repo)
    ui_state = store.load_ui()
    ui_state.screen("S01").selection = "refs/heads/scroll/15"
    ui_state.screen("S01").scroll = 0
    store.save_ui(ui_state)
    restarted = GaitApp(stable_ui.main)
    async with restarted.run_test(size=(100, 12)) as pilot:
        await pilot.pause()
        dashboard = current_screen(restarted)
        assert isinstance(dashboard, Dashboard)
        listing = dashboard.listing
        assert listing.selected and listing.selected.key == "refs/heads/scroll/15"
        assert_selection_visible(listing)
