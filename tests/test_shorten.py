"""Check path label width and role preservation."""

from gait.core.shorten import cell_width, shorten_branch, shorten_role, shorten_worktree


def test_shorten_branch_and_backup() -> None:
    assert shorten_branch("one/two/a123", 7) == "…o/a123"
    assert shorten_branch("feature/a-very-long-3", 6) == "…/a-…3"
    assert shorten_branch("bak/123456789", 10) == "bak/12345…"
    assert shorten_branch("short", 0) == ""
    assert cell_width(shorten_branch("feature/投票機能", 7)) <= 7


def test_shorten_roles_and_worktrees() -> None:
    assert shorten_role("feature/polls", "branch", 16).endswith(" (branch)")
    assert shorten_worktree("⌂ worktree DTB-polls", 11) == "⌂ DTB-polls"
