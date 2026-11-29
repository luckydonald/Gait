"""Validate Paseo's real CLI field names and directory matching."""

from pathlib import Path

import pytest

from gait.core.paseo import Paseo, PaseoOverview, Workspace, parse_agents, parse_workspaces
from tests.fixtures.demo_repo import DemoRepo

DATA = Path(__file__).parent / "fixtures" / "data"


def test_paseo_json() -> None:
    spaces = parse_workspaces((DATA / "paseo-workspaces.json").read_bytes())
    agents = parse_agents((DATA / "paseo-agents.json").read_bytes())
    overview = PaseoOverview(spaces, agents)
    workspace = overview.workspace_at(Path("/tmp/gait-demo/DTB-polls"))
    assert workspace is not None
    assert workspace.id == "workspace-feature"
    assert workspace.background
    assert overview.agents_in(workspace) == agents
    assert overview.workspace_at(Path("/tmp/gait-demo/other")) is None


@pytest.mark.paseo
async def test_live_paseo_workspaces(
    paseo_cli: str, paseo_workspaces: tuple[Workspace, ...], demo_repo: DemoRepo,
) -> None:
    overview = await Paseo(paseo_cli, demo_repo.main).overview()
    active_ids = {space.id for space in overview.workspaces}
    assert {space.id for space in paseo_workspaces} <= active_ids
    assert {space.path.resolve() for space in paseo_workspaces} == {demo_repo.main, demo_repo.feature}
    assert all(space.background for space in paseo_workspaces)
