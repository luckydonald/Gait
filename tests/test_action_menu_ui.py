"""Exercise the dashboard action overlay and compact footer."""

import pytest
from textual.pilot import Pilot

from gait.core.state import OperationState
from gait.ui.app import GaitApp
from gait.ui.dialogs.actions import ActionMenu
from gait.ui.screens.base import GaitScreen
from gait.ui.screens.cleanup import CleanupScreen
from gait.ui.screens.dashboard import Dashboard
from gait.ui.screens.repository_view import CheckoutRow
from gait.ui.screens.setup import OperationSetup
from gait.ui.screens.worktrees import Worktrees
from gait.ui.widgets.chrome import KeyFooter, ReasonBanner
from tests.fixtures.demo_repo import DemoRepo, git
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare

SHORTCUTS = (
    ("1", "r", "rebase", "rebase+ff into main"),
    ("2", "m", "merge", "merge into main"),
    ("3", "b", "base", "base/base"),
    ("4", "f", "fetch", "fetch --all"),
    ("5", "p", "pull", "pull"),
    ("6", "x", "cleanup", "cleanup"),
)


@pytest.fixture
def dispatched(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, CheckoutRow | None, GaitScreen]]:
    calls: list[tuple[str, CheckoutRow | None, GaitScreen]] = []

    async def record(app: GaitApp, name: str, row: CheckoutRow | None, *, screen: GaitScreen) -> None:
        calls.append((name, row, screen))

    monkeypatch.setattr(GaitApp, "dashboard_action", record)
    return calls


async def open_action_menu(app: GaitApp, pilot: Pilot[None]) -> ActionMenu:
    await pilot.press("a")
    menu = current_screen(app)
    assert isinstance(menu, ActionMenu)
    return menu


async def test_number_and_letter_shortcuts_run_the_same_local_actions(
    stable_ui: DemoRepo, dispatched: list[tuple[str, CheckoutRow | None, GaitScreen]],
) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(51, 21)) as pilot:
        await pilot.press("down")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        checkout = dashboard.selected_checkout
        assert checkout and checkout.name == "feature/polls"
        menu = await open_action_menu(app, pilot)
        assert [row.label.plain for row in menu.listing.rows[:6]] == [
            f"{number}  {letter}) {label}" for number, letter, _, label in SHORTCUTS
        ]
        assert {entry.action for entry, _ in menu.options[6:]} == {"log", "worktrees", "remotes"}
        await pilot.press("c", "A")
        assert current_screen(app) is menu
        await pilot.press("a")
        assert current_screen(app) is dashboard and not dispatched

        for number, letter, action, _ in SHORTCUTS:
            for key in (number, letter):
                await pilot.press("a", key)
                assert current_screen(app) is dashboard
                assert dispatched.pop() == (action, checkout, dashboard)
        await pilot.press("a", "l")
        assert dispatched.pop() == ("log", checkout, dashboard)

        await pilot.press("a", "w")
        assert isinstance(current_screen(app), Worktrees)
        assert not dispatched
        await pilot.press("escape", "a", "down", "enter")
        assert dispatched == [("merge", checkout, dashboard)]


async def test_remote_actions_keep_numbers_and_use_distinct_fetch_keys(
    stable_ui: DemoRepo, dispatched: list[tuple[str, CheckoutRow | None, GaitScreen]],
) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("end")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        checkout = dashboard.selected_checkout
        assert checkout and checkout.name == "base/base"
        menu = await open_action_menu(app, pilot)
        rows = menu.listing.rows
        assert [row.label.plain[:1] for row in rows[:6]] == list("123456")
        assert rows[0].label.style == "dim" and rows[5].label.style == "dim"
        assert rows[3].label.plain == "4  F) fetch --all"
        assert rows[6].label.plain.strip() == "f) fast-forward"
        await pilot.press("enter")
        reason = dashboard.query_one(ReasonBanner)
        assert current_screen(app) is dashboard and "Rebase is unavailable on a remote branch." in str(reason.content)
        for key, expected in (("1", "remote branch"), ("r", "remote branch"), ("6", "local branch"), ("x", "local branch")):
            await pilot.press("a", key)
            assert current_screen(app) is dashboard and reason.display and expected in str(reason.content)
        assert not dispatched
        for key, action in (("4", "fetch"), ("F", "fetch"), ("f", "fast-forward"), ("m", "merge")):
            await pilot.press("a", key)
            assert dispatched.pop() == (action, checkout, dashboard)


@pytest.mark.parametrize("detached", [False, True])
async def test_cleanup_requires_a_local_branch_other_than_main(
    stable_ui: DemoRepo, detached: bool, dispatched: list[tuple[str, CheckoutRow | None, GaitScreen]],
) -> None:
    if detached:
        git(stable_ui.feature, stable_ui.env, "switch", "--detach")
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        if detached:
            await pilot.press("down")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        menu = await open_action_menu(app, pilot)
        assert menu.listing.rows[5].label.style == "dim"
        await pilot.press("6")
        assert current_screen(app) is dashboard
        assert "Cleanup needs a local branch other than main." in str(dashboard.query_one(ReasonBanner).content)
        assert not dispatched


async def test_operation_adds_continue_and_abort_and_dims_blocked_entries(
    stable_ui: DemoRepo, dispatched: list[tuple[str, CheckoutRow | None, GaitScreen]],
) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        app.operation = OperationState(
            kind="rebase", worktree=stable_ui.feature, branch="feature/polls", destination="deploy4", phase="paused",
        )
        await pilot.press("down")
        menu = await open_action_menu(app, pilot)
        assert [row.label.plain.strip() for row in menu.listing.rows[-2:]] == ["c) continue", "A) abort"]
        assert [index for index, row in enumerate(menu.listing.rows) if row.label.style == "dim"] == [0, 1, 2, 4, 5]
        await pilot.press("2")
        assert not dispatched
        assert "Finish or abort the current operation first." in str(dashboard.query_one(ReasonBanner).content)
        await pilot.press("a", "c", "a", "A")
        assert [name for name, _, _ in dispatched] == ["resume", "abort"]


async def test_actions_follow_dashboard_level_and_can_run_from_deep_panes(
    stable_ui: DemoRepo, dispatched: list[tuple[str, CheckoutRow | None, GaitScreen]],
) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("left", "a")
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard) and dashboard.focus_level == 0
        assert "a) actions" not in dashboard.query_one(KeyFooter).render().plain
        await pilot.press("right")
        checkout = dashboard.selected_checkout
        for level in range(1, 6):
            assert dashboard.focus_level == level
            assert "a) actions" in dashboard.query_one(KeyFooter).render().plain
            menu = await open_action_menu(app, pilot)
            assert checkout and menu.heading.endswith(checkout.name)
            if level <= 2:
                await pilot.press("escape", "right")
                if level == 1:
                    await pilot.press("down")
            else:
                await pilot.press("5", "p")
                assert current_screen(app) is dashboard
                assert dispatched.pop() == ("pull", checkout, dashboard) and not dispatched
                await pilot.press("right")


async def test_compact_footer_hides_labels_but_keeps_checkout_keys_and_updates_after_resize(
    stable_ui: DemoRepo, dispatched: list[tuple[str, CheckoutRow | None, GaitScreen]],
) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        dashboard = current_screen(app)
        assert isinstance(dashboard, Dashboard)
        footer = dashboard.query_one(KeyFooter)
        checkout_labels = ("r) rebase", "m) merge", "b) base/base", "l) commits", "w) worktrees", "f) fetch", "p) pull")
        for width, height, compact in ((59, 30, True), (60, 24, True), (60, 25, False), (100, 12, True), (100, 30, False)):
            menu = await open_action_menu(app, pilot)
            await pilot.resize_terminal(width, height)
            assert current_screen(app) is menu
            await pilot.press("a")
            assert current_screen(app) is dashboard and footer.visible
            labels = footer.render().plain
            assert "a) actions" in labels
            assert all((label not in labels) == compact for label in checkout_labels)
            assert footer.region.height == labels.count("\n") + 1
        await pilot.resize_terminal(39, 21)
        await pilot.press("r", "m", "b", "l", "f", "F", "p")
        assert [name for name, _, _ in dispatched] == ["rebase", "merge", "base", "log", "fetch", "fetch", "pull"]
        await pilot.press("w")
        assert isinstance(current_screen(app), Worktrees)
        await pilot.press("escape", "end")
        assert not any(label in footer.render().plain for label in ("f) fast-forward", "F) fetch"))
        await pilot.press("f", "F")
        assert [name for name, _, _ in dispatched[-2:]] == ["fast-forward", "fetch"]


async def test_menu_routes_real_setup_and_cleanup_to_the_selected_checkout(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("down", "right", "right", "a", "1")
        setup = current_screen(app)
        assert isinstance(setup, OperationSetup)
        assert setup.kind == "rebase" and setup.source.name == "feature/polls"
        await pilot.press("escape", "left", "left", "end", "up", "a", "6")
        cleanup = current_screen(app)
        assert isinstance(cleanup, CleanupScreen) and cleanup.cleanup.branch.name == "fix/login"


@pytest.mark.parametrize(("size", "select_remote"), [((39, 21), True), ((51, 21), False), ((100, 30), True)])
def test_action_menu_snapshot(
    size: tuple[int, int], select_remote: bool, stable_ui: DemoRepo, snap_compare: SnapCompare,
) -> None:
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.press("end" if select_remote else "down")
        await open_action_menu(app, pilot)

    assert snap_compare(app, terminal_size=size, run_before=drive)
