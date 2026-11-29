"""Repository and opt-in daemon fixtures."""

import subprocess
from functools import partial
from pathlib import Path
from shutil import which
from uuid import uuid4

import pytest
from pydantic import AliasChoices, BaseModel, Field

from gait.core.paseo import Workspace, parse_workspaces
from tests.fixtures.demo_repo import DemoRepo, build_demo


@pytest.fixture(autouse=True)
def isolate_state_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


@pytest.fixture
def demo_repo(tmp_path: Path, request: pytest.FixtureRequest) -> DemoRepo:
    repo = build_demo(tmp_path)
    request.addfinalizer(repo.close)
    return repo


@pytest.fixture
def isolated_demo(demo_repo: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> DemoRepo:
    for key, value in demo_repo.env.items():
        monkeypatch.setenv(key, value)
    return demo_repo


class RegisteredProject(BaseModel):
    id: str = Field(validation_alias=AliasChoices("projectId", "id"))


def paseo_command(executable: str, *args: str) -> bytes:
    result = subprocess.run([executable, *args], check=True, capture_output=True, timeout=12)
    return result.stdout


@pytest.fixture(scope="session")
def paseo_cli() -> str:
    executable = which("paseo")
    if executable is None:
        pytest.skip("paseo is not installed")
    try:
        paseo_command(executable, "status")
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        pytest.skip("the Paseo daemon did not answer paseo status")
    data = paseo_command(executable, "workspace", "ls", "--background", "--json")
    for workspace in parse_workspaces(data):
        if workspace.title.startswith("gait-test-"):
            paseo_command(executable, "workspace", "archive", workspace.id)
    return executable


@pytest.fixture
def paseo_workspaces(
    paseo_cli: str, demo_repo: DemoRepo, request: pytest.FixtureRequest,
) -> tuple[Workspace, ...]:
    data = paseo_command(paseo_cli, "project", "create", demo_repo.main.as_posix(), "--json")
    project = RegisteredProject.model_validate_json(data)
    request.addfinalizer(partial(paseo_command, paseo_cli, "project", "delete", project.id))
    run_id = uuid4().hex

    def archive(workspace_id: str) -> None:
        paseo_command(paseo_cli, "workspace", "archive", workspace_id)

    spaces: list[Workspace] = []
    for worktree in (demo_repo.main, demo_repo.feature):
        data = paseo_command(
            paseo_cli, "workspace", "create", "--background", "--path", worktree.as_posix(),
            "--isolation", "local", "--project", project.id, "--title", f"gait-test-{run_id}-{worktree.name}", "--json",
        )
        workspace = Workspace.model_validate_json(data)
        request.addfinalizer(partial(archive, workspace.id))
        spaces.append(workspace)
    return tuple(spaces)
