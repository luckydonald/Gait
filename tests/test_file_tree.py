"""Changed paths are flattened into compact, selectable file rows."""

from pathlib import Path

from gait.core.file_tree import FileTreeRow, file_tree_rows


def test_file_tree_compacts_directories_and_keeps_each_file() -> None:
    paths = map(Path, (
        "src/gait/ui/widgets/detail.py", "src/gait/ui/screens/dashboard.py", "examples/one/file",
        "src/gait/ui/screens/history.py", "README.md", "README.md",
    ))
    assert file_tree_rows(paths) == [
        FileTreeRow("README.md", 0, Path("README.md")),
        FileTreeRow("examples/one/file", 0, Path("examples/one/file")),
        FileTreeRow("src/gait/ui/", 0),
        FileTreeRow("screens/", 1),
        FileTreeRow("dashboard.py", 2, Path("src/gait/ui/screens/dashboard.py")),
        FileTreeRow("history.py", 2, Path("src/gait/ui/screens/history.py")),
        FileTreeRow("widgets/detail.py", 1, Path("src/gait/ui/widgets/detail.py")),
    ]


def test_empty_tree_and_file_to_directory_change() -> None:
    assert file_tree_rows([]) == []
    assert file_tree_rows(map(Path, ("docs", "docs/deep/index.md", "docs/deep/setup.md"))) == [
        FileTreeRow("docs", 0, Path("docs")),
        FileTreeRow("docs/deep/", 0),
        FileTreeRow("index.md", 1, Path("docs/deep/index.md")),
        FileTreeRow("setup.md", 1, Path("docs/deep/setup.md")),
    ]
