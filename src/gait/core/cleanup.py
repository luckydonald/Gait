"""Plan and perform individually confirmed cleanup steps."""

from dataclasses import dataclass
from pathlib import Path
from shutil import rmtree
from tempfile import gettempdir
from typing import Literal

from gait.core.git.inprogress import detect_operation
from gait.core.git.repo import Branch, Repository, Worktree
from gait.core.operation import OperationError
from gait.core.paseo import Paseo, PaseoOverview, Workspace
from gait.core.replay_worktrees import checkout_for, operation_checkout
from gait.core.shorten import shortest_path
from gait.core.state import OperationState, StateStore

type CleanupAction = Literal["archive", "remove worktree", "delete branch", "remove state"]


@dataclass(frozen=True, slots=True)
class CleanupStep:
    action: CleanupAction
    heading: str
    details: str
    skip: bool = False


@dataclass(frozen=True, slots=True)
class Cleanup:
    repo: Repository
    branch: Branch
    destination: Branch
    worktree: Worktree | None
    paseo: Paseo | None
    workspace: Workspace | None
    agents: int
    operation: OperationState | None

    def may_remove_checkout(self, action: CleanupAction) -> bool:
        return action == "remove worktree" or (
            action == "archive" and self.workspace is not None and self.workspace.isolation == "worktree"
        )

    @property
    def steps(self) -> tuple[CleanupStep, ...]:
        tree, space, state = self.worktree, self.workspace, self.operation
        return (
            CleanupStep(
                "archive", f'Archive Paseo workspace "{space.title}"' if space else "Archive Paseo workspace",
                self.archive_details(space),
                space is None,
            ),
            CleanupStep(
                "remove worktree", f"Remove Git worktree {tree.path.name}" if tree else "Remove Git worktree",
                "Deletes the worktree directory." if tree else "There is no linked checkout for this branch.",
                tree is None,
            ),
            CleanupStep(
                "delete branch", f"Delete branch {self.branch.name}",
                f"All commits are in {self.destination.name}. Existing backup tags stay.",
            ),
            CleanupStep(
                "remove state", "Remove .gait operation state",
                "Removes state.json, commit-msg.txt, continue.md and editor links." if state else "No saved operation belongs to this branch.",
                state is None,
            ),
        )

    def archive_details(self, workspace: Workspace | None) -> str:
        if workspace is None:
            return "No matching Paseo workspace."
        details = f"Its {self.agents} agent(s) stop. Paseo retains their chat history."
        if workspace.isolation == "worktree":
            details += " Paseo may remove its managed checkout."
        return details

    async def dirty_paths(self) -> tuple[Path, ...]:
        tree = await checkout_for(self.repo, self.branch.ref)
        if tree is None or not tree.path.exists():
            return ()
        repo = await operation_checkout(self.repo, tree.path)
        return tuple(item.path for item in (await repo.status()).entries)

    async def perform(self, action: CleanupAction, *, force: bool = False) -> bool:
        store = StateStore(self.repo)
        with store.operation_lock():
            active = store.load_operation()
            if active is not None and active.phase != "completed":
                raise OperationError("Finish or abort the active operation first.")
            if action == "remove state":
                if self.operation is None or active is None or active.operation_id != self.operation.operation_id:
                    return False
                remove_editor_links(await editor_link_dirs(self.repo, self.worktree), active.operation_id)
                store.clear_operation()
                return True

            await self.verify_refs()
            assigned = await checkout_for(self.repo, self.branch.ref)
            if self.may_remove_checkout(action) and assigned is not None and assigned.path.exists():
                checkout = await operation_checkout(self.repo, assigned.path)
                if await detect_operation(checkout):
                    raise OperationError("Finish or abort the Git operation in this worktree first.")
                if (await checkout.status()).dirty and not force:
                    raise OperationError("The worktree has uncommitted changes. Confirm its removal first.")
            if action == "archive":
                if self.workspace is None or self.paseo is None:
                    return False
                await self.paseo.run("workspace", "archive", self.workspace.id)
                return True
            if action == "remove worktree":
                if assigned is None:
                    return False
                if self.worktree is None or self.worktree.path != assigned.path:
                    raise OperationError("The branch moved to a different worktree. Open cleanup again.")
                if assigned.locked is not None:
                    raise OperationError("Git has locked this worktree.")
                flags = ("--force",) if force else ()
                await self.repo.git.run("worktree", "remove", *flags, "--", str(assigned.path))
                return True
            if assigned is not None:
                raise OperationError(f"Remove the checkout at {shortest_path(assigned.path)} before deleting the branch.")
            await self.repo.git.run("update-ref", "-d", self.branch.ref, self.branch.sha)
            return True

    async def verify_refs(self) -> None:
        if await self.repo.resolve(self.branch.ref) != self.branch.sha:
            raise OperationError("The source branch moved. Open cleanup again.")
        tip = await self.repo.resolve(self.destination.ref)
        if (await self.repo.git.run("merge-base", "--is-ancestor", self.branch.sha, tip, check=False)).returncode:
            raise OperationError(f"{self.branch.name} has commits outside {self.destination.name}.")


async def editor_link_dirs(repo: Repository, worktree: Worktree | None) -> set[Path]:
    dirs = {StateStore(repo).editor_directory}
    if worktree and worktree.path.exists():
        checkout = await operation_checkout(repo, worktree.path)
        dirs.add(StateStore(checkout).editor_directory)
    return dirs


def remove_editor_links(directories: set[Path], operation_id: str) -> None:
    if not operation_id:
        return
    temporary = Path(gettempdir()).resolve()
    owned: dict[Path, list[Path]] = {}
    for directory in directories:
        for path in directory.glob("gait-*"):
            if not path.is_symlink():
                continue
            target = path.resolve()
            marker = target / ".gait-editor"
            if target.parent != temporary or target.name != path.name or not marker.is_file():
                continue
            if marker.read_text(encoding="utf-8") == operation_id:
                owned.setdefault(target, []).append(path)
    for target, links in owned.items():
        for link in links:
            link.unlink(missing_ok=True)
        rmtree(target)


async def prepare_cleanup(
    repo: Repository, branch_name: str, paseo: Paseo | None = None, overview: PaseoOverview | None = None,
) -> Cleanup:
    current = StateStore(repo).load_operation()
    if current is not None and current.phase != "completed":
        raise OperationError("Finish or abort the active operation first.")
    state = current if current and current.branch == branch_name else None
    tree_list = await repo.worktrees()
    primary = tree_list[0]
    branches = {item.ref: item for item in await repo.branches()}
    source = branches.get("refs/heads/" + branch_name)
    if source is None:
        raise OperationError(f"No local branch named {branch_name}.")
    destination_ref = state.destination_ref if state and state.destination_ref else primary.ref
    destination = branches.get(destination_ref or "")
    if destination is None or source.ref == destination.ref or source.ref == primary.ref:
        raise OperationError("Choose a merged branch other than the primary checkout’s branch.")
    tree = next((tree for tree in tree_list[1:] if tree.ref == source.ref), None)
    space = overview.workspace_at(tree.path) if overview and tree else None
    agents = len(overview.agents_in(space)) if overview and space else 0
    result = Cleanup(repo, source, destination, tree, paseo, space, agents, state)
    await result.verify_refs()
    return result
