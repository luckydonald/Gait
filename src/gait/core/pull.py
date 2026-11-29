"""Preview the checked-out branch's configured upstream before pulling."""

import asyncio
from dataclasses import dataclass
from typing import Literal

from gait.core.backup import create_backup_tag
from gait.core.fetch import FetchReport
from gait.core.git.repo import Branch, Commit, Repository
from gait.core.git.runner import CommandError
from gait.core.operation import OperationError, OperationPlan
from gait.core.replay_worktrees import fast_forward, require_clean
from gait.core.state import StateStore

type PullStrategy = Literal["rebase", "merge", "ff-only"]


@dataclass(frozen=True, slots=True)
class PullPreview:
    local: Branch
    upstream: Branch
    incoming: tuple[Commit, ...]
    outgoing: tuple[Commit, ...]

    @property
    def divergence(self) -> str:
        if not (self.outgoing and self.incoming):
            return ""
        return (
            f"Fast-forward only is not possible: {self.local.name} and {self.upstream.name} "
            f"diverged ({len(self.outgoing)} local, {len(self.incoming)} incoming)."
        )


async def local_branch(repo: Repository) -> Branch:
    await require_clean(repo, "The pull checkout")
    status = await repo.status()
    if not status.branch or not status.head:
        raise OperationError("Check out a local branch with commits before pulling.")
    branch = next((branch for branch in await repo.branches() if branch.ref == f"refs/heads/{status.branch}"), None)
    if branch is None or not branch.upstream:
        raise OperationError(f"{status.branch} has no configured upstream.")
    return branch


async def prepare_pull(repo: Repository, *, fetch: bool, reports: tuple[FetchReport, ...] = ()) -> PullPreview:
    local = await local_branch(repo)
    if fetch:
        remote = (await repo.git.text("config", "--get", f"branch.{local.name}.remote")).strip()
        if remote != ".":
            report = next((report for report in reports if report.remote == remote), None)
            if report is None:
                await repo.git.run("fetch", "--", remote, env={"GIT_TERMINAL_PROMPT": "0"})
            elif report.command.returncode:
                raise CommandError(report.command)
        if await local_branch(repo) != local:
            raise OperationError("The local branch changed during fetch. Open the pull preview again.")
    upstream = next((branch for branch in await repo.branches() if branch.ref == local.upstream), None)
    if upstream is None:
        raise OperationError(f"The upstream of {local.name} has no fetched tip.")
    incoming, outgoing = await asyncio.gather(
        repo.commits_between(local.sha, upstream.sha),
        repo.commits_between(upstream.sha, local.sha),
    )
    return PullPreview(local, upstream, tuple(reversed(incoming)), tuple(reversed(outgoing)))


async def verify_pull(repo: Repository, preview: PullPreview) -> None:
    if await local_branch(repo) != preview.local or await repo.resolve(preview.upstream.ref) != preview.upstream.sha:
        raise OperationError("The pull branches changed since preview. Open the pull preview again.")


async def pull_operation(repo: Repository, preview: PullPreview, strategy: PullStrategy) -> OperationPlan:
    await verify_pull(repo, preview)
    if strategy == "rebase":
        commits = tuple(commit for commit in reversed(preview.outgoing) if len(commit.parents) < 2)
        return OperationPlan(strategy, preview.local, preview.upstream, commits, fast_forward_destination=False)
    if strategy == "merge":
        return OperationPlan(strategy, preview.upstream, preview.local, tuple(reversed(preview.incoming)), fast_forward_destination=False)
    raise OperationError(preview.divergence or "There are no diverged commits to reconcile.")


async def fast_forward_pull(repo: Repository, preview: PullPreview) -> str:
    store = StateStore(repo)
    with store.operation_lock():
        state = store.load_operation()
        if state is not None and state.phase != "completed":
            raise OperationError("Finish or abort the current operation first.")
        await verify_pull(repo, preview)
        if preview.divergence:
            raise OperationError(preview.divergence)
        if not preview.incoming:
            return f"{preview.local.name} already contains {preview.upstream.name}."
        backup = await create_backup_tag(repo, preview.local.sha)
        await fast_forward(repo, preview.local.ref, preview.local.sha, preview.upstream.sha)
        return f"{preview.local.name} fast-forwarded {preview.local.sha[:7]} → {preview.upstream.sha[:7]}\n ✓ backup: {backup}"
