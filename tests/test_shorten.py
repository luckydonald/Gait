"""Check path label width and role preservation."""

from pathlib import Path

import pytest

from gait.core.shorten import cell_width, shorten_branch, shorten_role, shorten_worktree, shortest_path


def test_shorten_branch_and_backup() -> None:
    assert shorten_branch("one/two/a123", 7) == "…o/a123"
    assert shorten_branch("feature/a-very-long-3", 6) == "…/a-…3"
    assert shorten_branch("bak/123456789", 10) == "bak/12345…"
    assert shorten_branch("short", 0) == ""
    assert cell_width(shorten_branch("feature/投票機能", 7)) <= 7


def test_shorten_roles_and_worktrees() -> None:
    assert shorten_role("feature/polls", "branch", 16).endswith(" (branch)")
    assert shorten_worktree("⌂ worktree DTB-polls", 11) == "⌂ DTB-polls"


def test_shortest_path_compares_all_display_forms(monkeypatch: pytest.MonkeyPatch) -> None:
    home = Path("/Users/test-user")
    monkeypatch.setattr(Path, "home", lambda: home)
    base = home / "projects/gait/checkout"
    assert shortest_path(base / "file", base) == "file"
    assert shortest_path(Path("/tmp/repo"), base) == "/tmp/repo"
    assert shortest_path(home / "repo", base) == "~/repo"
    assert shortest_path(home) == "~/"
