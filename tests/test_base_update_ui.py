"""Drive the base direction recommendation and rebase warning."""

from textual.pilot import Pilot

from gait.ui.app import GaitApp
from gait.ui.dialogs.base_direction import BaseDirectionDialog
from gait.ui.dialogs.confirm import ConfirmDialog
from gait.ui.screens.setup import OperationSetup
from tests.fixtures.demo_repo import DemoRepo
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare


async def test_base_recommended_merge_opens_operation_setup(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("b")
        direction = current_screen(app)
        assert isinstance(direction, BaseDirectionDialog)
        assert direction.state.selection == "merge"
        await pilot.press("enter")
        screen = current_screen(app)
        assert isinstance(screen, OperationSetup)
        assert screen.kind == "merge"
        assert screen.source.name == "base/base"
        assert screen.destination.name == "deploy4"
        assert screen.plan and screen.plan.source.remote
        assert "base/base (branch)" in next(row.label.plain for row in screen.listing.rows if row.key == "source")


async def test_base_rebase_warning_defaults_to_cancel(stable_ui: DemoRepo) -> None:
    app = GaitApp(stable_ui.main)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("b", "down", "enter")
        confirm = current_screen(app)
        assert isinstance(confirm, ConfirmDialog) and not confirm.affirmative
        assert stable_ui.fork[:7] in confirm.message
        await pilot.press("enter")
        assert isinstance(current_screen(app), BaseDirectionDialog)
        await pilot.press("enter", "left", "enter")
        screen = current_screen(app)
        assert isinstance(screen, OperationSetup)
        assert screen.kind == "rebase"
        assert screen.source.name == "deploy4"
        assert screen.destination.name == "base/base"
        assert screen.plan and not screen.plan.fast_forward_destination
        await pilot.press("tab")
        assert screen.kind == "rebase"


def test_s04_snapshot(stable_ui: DemoRepo, snap_compare: SnapCompare) -> None:
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        await pilot.press("b")
        assert isinstance(current_screen(app), BaseDirectionDialog)

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)
