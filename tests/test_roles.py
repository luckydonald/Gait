"""Ensure Git stages are shown with operation roles."""

from gait.core.roles import GitStage, Roles


def test_stage_roles() -> None:
    roles = Roles("deploy4", "feature/polls", "destination")
    assert roles.label(GitStage.MAIN) == "deploy4 (destination)"
    assert roles.label(GitStage.BRANCH) == "feature/polls (branch)"
    assert roles.label(GitStage.BASE) == "base"
