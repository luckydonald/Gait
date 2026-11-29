"""Repository data presented by the dashboard and worktree screens."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from gait.core.git.inprogress import GitOperation, detect_operation
from gait.core.git.repo import AheadBehind, Branch, Repository, Status, Worktree
from gait.core.git.runner import CommandError
from gait.core.paseo import Paseo, PaseoOverview, Workspace


@dataclass(frozen=True, slots=True)
class CheckoutRow:
    key: str
    branch: Branch | None
    worktree: Worktree | None
    status: Status | None
    counts: AheadBehind | None
    workspace: Workspace | None
    head: str | None

    @property
    def name(self) -> str:
        if self.branch:
            return self.branch.name
        if self.head:
            return "detached"
        return "—"

    @property
    def commit_ref(self) -> str | None:
        return self.branch.ref if self.branch else self.head


@dataclass(frozen=True, slots=True)
class RepositoryView:
    repo: Repository
    primary: Path
    main_branch: str
    status: Status
    rows: tuple[CheckoutRow, ...]
    adopted: tuple[Path, GitOperation] | None
    paseo: Paseo | None
    overview: PaseoOverview | None
    incoming_main: CheckoutRow | None = None


async def paseo_overview(paseo: Paseo | None) -> PaseoOverview | None:
    if paseo is None:
        return None
    try:
        return await paseo.overview()
    except (OSError, CommandError, TimeoutError, ValidationError):
        return None


async def load_repository_view(repo: Repository, *, preview_from: RepositoryView | None = None) -> RepositoryView:
    paseo = Paseo.find(repo.root)

    async def overview_for_view() -> PaseoOverview | None:
        return preview_from.overview if preview_from else await paseo_overview(paseo)

    trees, branches, status, overview = await asyncio.gather(
        repo.worktrees(), repo.branches(), repo.status(), overview_for_view()
    )
    primary = trees[0]
    by_ref = {branch.ref: branch for branch in branches}
    main_ref = primary.ref
    if main_ref is None:
        main_ref = next((ref for ref in ("refs/heads/main", "refs/heads/master") if ref in by_ref), None)
    main = by_ref.get(main_ref or "")
    present: set[str] = set()
    adopted: list[tuple[Path, GitOperation]] = []

    async def load_counts(branch: Branch | None) -> AheadBehind | None:
        if branch is None or main is None or branch.remote or branch.ref == main.ref:
            return None
        return await repo.ahead_behind(branch.sha, main.sha)

    async def tree_row(tree: Worktree) -> CheckoutRow:
        branch = by_ref.get(tree.ref or "")
        tree_status = None
        if not tree.bare and tree.prunable is None and tree.path.is_dir():
            check = repo if tree.path == repo.root else await Repository.open(tree.path)
            tree_status, operation = await asyncio.gather(check.status(), detect_operation(check))
            if operation is not None:
                adopted.append((tree.path, operation))
        workspace = overview.workspace_at(tree.path) if overview else None
        return CheckoutRow(
            tree.path.as_posix(), branch, tree, tree_status, await load_counts(branch), workspace, tree.head
        )

    rows = await asyncio.gather(*(tree_row(tree) for tree in trees))
    present.update(row.branch.ref for row in rows if row.branch is not None)

    async def branch_row(branch: Branch) -> CheckoutRow:
        return CheckoutRow(branch.ref, branch, None, None, await load_counts(branch), None, branch.sha)

    rows.extend(await asyncio.gather(*(branch_row(branch) for branch in branches if branch.ref not in present)))
    if overview:
        represented = {row.workspace.id for row in rows if row.workspace}
        projects = {row.workspace.project_id for row in rows if row.workspace and row.workspace.project_id}
        projects.update(project.id for project in overview.projects if project.path.resolve() == primary.path.resolve())
        rows.extend(
            CheckoutRow(space.id, None, None, None, None, space, None)
            for space in overview.workspaces if space.id not in represented and space.project_id in projects
        )
    upstream = by_ref.get(main.upstream or f"refs/remotes/origin/{main.name}") if main else None
    incoming_main = None
    if main and upstream and upstream.remote and upstream.sha != main.sha:
        counts = await repo.ahead_behind(upstream.sha, main.sha)
        if counts.ahead:
            incoming_main = CheckoutRow(upstream.ref, upstream, None, None, counts, None, upstream.sha)
    active = next((item for item in adopted if item[0] == repo.root), None)
    if active is None and adopted:
        active = min(adopted, key=lambda item: item[0])
    return RepositoryView(repo, primary.path, main.name if main else status.branch or "HEAD", status, tuple(rows), active, paseo, overview, incoming_main)
