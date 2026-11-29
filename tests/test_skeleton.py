"""Exercise the installed entry point and startup screen."""

import subprocess
import sys
from collections.abc import Awaitable, Callable
from importlib.metadata import version
from pathlib import Path
from typing import Protocol

import pytest
from textual.pilot import Pilot

from gait.ui.app import GaitApp
from gait.ui.widgets.chrome import KeyFooter, TitleBar


class SnapCompare(Protocol):
    def __call__(
        self, app: GaitApp, *, terminal_size: tuple[int, int],
        press: tuple[str, ...] = (), run_before: Callable[[Pilot[None]], Awaitable[None]] | None = None,
    ) -> bool: ...


def test_version(tmp_path: Path) -> None:
    executable = Path(sys.executable).with_name("gait")
    result = subprocess.run(
        [executable, "--version"], cwd=tmp_path, text=True, capture_output=True, check=True
    )
    assert result.stdout == f"gait {version('gait')}\n"


async def test_startup_chrome(tmp_path: Path) -> None:
    app = GaitApp(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        title = app.query_one(TitleBar).render().plain
        assert title.startswith(" Gait  ") and tmp_path.name in title
        assert "q) quit" in app.query_one(KeyFooter).render().plain
        await pilot.press("q")
    assert app.return_code == 0


def test_s00_snapshot(snap_compare: SnapCompare, monkeypatch: pytest.MonkeyPatch) -> None:
    def find_paseo(name: str) -> str | None:
        return "/usr/local/bin/paseo" if name == "paseo" else None

    monkeypatch.setattr("gait.ui.app.which", find_paseo)
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert snap_compare(GaitApp(Path("/projects/Python/DockerTgBot")), terminal_size=(100, 30))
