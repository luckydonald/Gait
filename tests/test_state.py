"""Check the shared state paths and independent screen preferences."""

from pathlib import Path

from gait.core.git.repo import Repository
from gait.core.state import OperationState, StateStore
from tests.fixtures.demo_repo import DemoRepo


async def test_operation_and_ui_have_independent_lifetimes(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    main = StateStore(await Repository.open(demo.main))
    feature = StateStore(await Repository.open(demo.feature))
    assert main.operation_path == feature.operation_path
    assert main.editor_directory != feature.editor_directory
    assert main.load_operation() is None
    state = OperationState(kind="rebase", worktree=demo.feature, branch="feature/polls", destination="deploy4")
    feature.save_operation(state)
    assert main.load_operation() == state
    state.index = 1
    main.save_operation(state)
    assert feature.load_operation() == state

    ui = main.load_ui()
    ui.screen("S02").selection = "feature/polls"
    ui.screen("S02").expanded = ["feature"]
    main.save_ui(ui)
    feature.clear_operation()
    assert main.load_operation() is None
    assert feature.load_ui().screen("S02") == ui.screen("S02")
    assert feature.load_ui().screen("S01").selection is None
    assert set(main.directory.iterdir()) == {main.ui_path}


def test_atomic_write_replaces_previous_file(tmp_path: Path) -> None:
    from gait.core.state import atomic_write

    file = tmp_path / "sub" / "data"
    atomic_write(file, "older")
    atomic_write(file, "new")
    assert file.read_text() == "new"
    assert list(file.parent.iterdir()) == [file]
