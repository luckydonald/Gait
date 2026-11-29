"""Read local workspace and agent metadata through the Paseo CLI."""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from shutil import which

from pydantic import BaseModel, Field, TypeAdapter

from gait.core.git.runner import CommandResult, run_command


class Workspace(BaseModel):
    id: str = Field(validation_alias="workspaceId")
    path: Path = Field(validation_alias="cwd")
    title: str = Field(validation_alias="name")
    background: bool = False
    isolation: str = "local"
    project_id: str | None = Field(default=None, validation_alias="project")


class Agent(BaseModel):
    id: str
    path: Path = Field(validation_alias="cwd")
    title: str = Field(validation_alias="name")
    workspace_id: str | None = Field(default=None, validation_alias="workspaceId")
    status: str


class Project(BaseModel):
    id: str = Field(validation_alias="projectId")
    path: Path


@dataclass(frozen=True, slots=True)
class PaseoOverview:
    workspaces: tuple[Workspace, ...]
    agents: tuple[Agent, ...]
    projects: tuple[Project, ...] = ()

    def workspace_at(self, path: Path) -> Workspace | None:
        matches = (space for space in self.workspaces if space.path.resolve() == path.resolve())
        return min(matches, key=lambda space: space.background, default=None)

    def agents_in(self, workspace: Workspace) -> tuple[Agent, ...]:
        return tuple(agent for agent in self.agents if agent.workspace_id == workspace.id)


@dataclass(frozen=True, slots=True)
class Paseo:
    executable: str
    cwd: Path

    @classmethod
    def find(cls, cwd: Path) -> Paseo | None:
        executable = which("paseo")
        return cls(executable, cwd) if executable else None

    async def run(self, *args: str, check: bool = True) -> CommandResult:
        async with asyncio.timeout(8):
            return await run_command(self.executable, *args, cwd=self.cwd, check=check)

    async def overview(self) -> PaseoOverview:
        workspaces, agents, projects = await asyncio.gather(
            self.run("workspace", "ls", "--background", "--json"),
            self.run("ls", "--global", "--background", "--json"),
            self.run("project", "ls", "--json"),
        )
        return PaseoOverview(
            parse_workspaces(workspaces.stdout), parse_agents(agents.stdout), parse_projects(projects.stdout)
        )


def parse_workspaces(data: bytes) -> tuple[Workspace, ...]:
    return TypeAdapter(tuple[Workspace, ...]).validate_json(data)


def parse_agents(data: bytes) -> tuple[Agent, ...]:
    return TypeAdapter(tuple[Agent, ...]).validate_json(data)


def parse_projects(data: bytes) -> tuple[Project, ...]:
    return TypeAdapter(tuple[Project, ...]).validate_json(data)
