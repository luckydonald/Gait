"""Determine how the current branch acquired the shared base."""

import asyncio
from dataclasses import dataclass
from typing import Literal

from gait.core.git.repo import Branch, Commit, Repository
from gait.core.operation import OperationError

type BaseDirection = Literal["merge", "rebase"]


@dataclass(frozen=True, slots=True)
class BaseHistory:
    local: Branch
    shared: Branch
    incoming: int
    fork: str | None
    last_merge: Commit | None

    @property
    def recommended(self) -> BaseDirection:
        return "merge" if self.last_merge else "rebase"


async def inspect_base(repo: Repository) -> BaseHistory:
    status, branches = await asyncio.gather(repo.status(), repo.branches())
    refs = {branch.ref: branch for branch in branches}
    shared = refs.get("refs/remotes/base/base")
    if shared is None:
        raise OperationError("No base/base tracking branch is available.")
    local = refs.get(f"refs/heads/{status.branch}")
    if local is None:
        raise OperationError("Check out a local branch before updating from base/base.")

    shared_history, local_history, merges, counts = await asyncio.gather(
        repo.git.text("rev-list", "--first-parent", shared.sha),
        repo.git.text("rev-list", "--first-parent", local.sha),
        repo.read_log("--first-parent", "--merges", local.sha),
        repo.ahead_behind(local.sha, shared.sha),
    )
    shared_chain = shared_history.splitlines()
    shared_ids = set(shared_chain)
    fork = next((sha for sha in local_history.splitlines() if sha in shared_ids), None)
    last_merge = next((commit for commit in merges if shared_ids.intersection(commit.parents[1:])), None)
    if last_merge and fork == shared_chain[-1]:
        fork = None  # A shared root alone gives no direction of branching.
    return BaseHistory(local, shared, counts.behind, fork, last_merge)
