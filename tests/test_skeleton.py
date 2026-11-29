"""Exercise the installed entry point and startup screen."""

import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Protocol

import pytest

from textual.widgets import Static

from gait.ui.app import GaitApp


class SnapCompare(Protocol):
    def __call__(self, app: GaitApp, *, terminal_size: tuple[int, int]) -> bool: ...


def test_version(tmp_path: Path) -> None:
    executable = Path(sys.executable).with_name("gait")
    result = subprocess.run(
        [executable, "--version"], cwd=tmp_path, text=True, capture_output=True, check=True
    )
    assert result.stdout == f"gait {version('gait')}\n"


async def test_startup_chrome(tmp_path: Path) -> None:
    app = GaitApp(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        assert str(app.query_one("#title-bar", Static).content).startswith(f" Gait  {tmp_path.resolve()}")
        assert str(app.query_one("#key-footer", Static).content) == " q) quit"
        await pilot.press("q")
    assert app.return_code == 0


def test_s00_snapshot(snap_compare: SnapCompare, monkeypatch: pytest.MonkeyPatch) -> None:
    def find_paseo(name: str) -> str | None:
        return "/usr/local/bin/paseo" if name == "paseo" else None

    monkeypatch.setattr("gait.ui.app.which", find_paseo)
    assert snap_compare(GaitApp(Path("/projects/Python/DockerTgBot")), terminal_size=(100, 30))
