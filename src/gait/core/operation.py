"""Immutable inputs to a Git replay, previewed before the worktree is changed."""

import asyncio
from dataclasses import dataclass

from gait.core.git.repo import Branch, Commit, Repository
from gait.core.state import ConflictMode, OperationKind


class OperationError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class OperationPlan:
    kind: OperationKind
    source: Branch
    destination: Branch
    commits: tuple[Commit, ...]
    mode: ConflictMode = "direct"
    fast_forward_destination: bool = True
    push_remote: str = ""
    push_ref: str = ""


async def prepare_operation(
    repo: Repository,
    kind: OperationKind,
    source: Branch,
    destination: Branch,
    mode: ConflictMode = "direct",
    *,
    fast_forward_destination: bool = True,
) -> OperationPlan:
    if kind not in {"rebase", "merge", "cherry-pick"}:
        raise OperationError(f"Preparing a {kind} operation is unavailable.")
    if source.ref == destination.ref:
        raise OperationError("Choose different source and destination branches.")
    if kind == "rebase" and source.remote:
        raise OperationError("Choose a local source branch for rebase.")
    if destination.remote and (kind != "rebase" or fast_forward_destination):
        raise OperationError("Choose a local destination branch.")
    source_head, destination_head = await asyncio.gather(repo.resolve(source.ref), repo.resolve(destination.ref))
    source = Branch(source.ref, source_head, source.upstream)
    destination = Branch(destination.ref, destination_head, destination.upstream)
    commits = await repo.commits_between(destination_head, source_head, omit_merges=kind == "rebase")
    if kind == "merge" and not commits:
        raise OperationError(f"{destination.name} already contains {source.name}.")
    return OperationPlan(kind, source, destination, tuple(commits), mode, fast_forward_destination)
