"""Preview the checked-out branch's configured upstream before pulling."""

import asyncio
from dataclasses import dataclass, replace
from typing import Literal

from gait.core.backup import create_backup_tag
from gait.core.fetch import FetchReport
from gait.core.git.repo import Branch, Commit, Repository
from gait.core.git.runner import CommandError
from gait.core.operation import OperationError, OperationPlan
from gait.core.replay_worktrees import checkout_for, fast_forward, operation_checkout, require_clean
from gait.core.state import StateStore

type PullStrategy = Literal["rebase", "merge", "ff-only", "force-push", "reverse-rebase"]


@dataclass(frozen=True, slots=True)
class PullPreview:
    local: Branch
    upstream: Branch
    incoming: tuple[Commit, ...]
    outgoing: tuple[Commit, ...]
    require_current_checkout: bool = False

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
    return replace(await compare_upstream(repo, local, upstream), require_current_checkout=True)


async def compare_upstream(repo: Repository, local: Branch, upstream: Branch) -> PullPreview:
    incoming, outgoing = await asyncio.gather(
        repo.commits_between(local.sha, upstream.sha),
        repo.commits_between(upstream.sha, local.sha),
    )
    return PullPreview(local, upstream, tuple(reversed(incoming)), tuple(reversed(outgoing)))


async def verify_pull(repo: Repository, preview: PullPreview) -> None:
    branches = {branch.ref: branch for branch in await repo.branches()}
    local = await local_branch(repo) if preview.require_current_checkout else branches.get(preview.local.ref)
    if local != preview.local or branches.get(preview.upstream.ref) != preview.upstream:
        raise OperationError("The pull branches changed since preview. Open the pull preview again.")


async def upstream_push_target(repo: Repository, preview: PullPreview) -> tuple[str, str]:
    await verify_pull(repo, preview)
    if preview.local.upstream is None and preview.upstream.ref == f"refs/remotes/origin/{preview.local.name}":
        return "origin", preview.local.ref
    fields = await repo.git.text(
        "for-each-ref", "--format=%(upstream:remotename)%00%(upstream:remoteref)", preview.local.ref,
    )
    remote, _, ref = fields.rstrip("\n").partition("\0")
    if not remote or remote == "." or not ref.startswith("refs/heads/"):
        raise OperationError("The upstream must refer to a branch on a remote.")
    return remote, ref


async def push_with_lease(repo: Repository, remote: str, ref: str, expected: str, tip: str) -> None:
    urls = (await repo.git.text("remote", "get-url", "--push", "--all", "--", remote)).splitlines()
    if len(urls) != 1:
        raise OperationError("A force push requires exactly one push URL for the upstream remote.")
    await repo.git.run(
        "push", f"--force-with-lease={ref}:{expected}", "--", remote, f"{tip}:{ref}",
        env={"GIT_TERMINAL_PROMPT": "0"},
    )


async def overwrite_upstream(repo: Repository, preview: PullPreview) -> str:
    store = StateStore(repo)
    with store.operation_lock():
        state = store.load_operation()
        if state is not None and state.phase != "completed":
            raise OperationError("Finish or abort the current operation first.")
        remote, ref = await upstream_push_target(repo, preview)
        backup = await create_backup_tag(repo, preview.upstream.sha)
        await push_with_lease(repo, remote, ref, preview.upstream.sha, preview.local.sha)
    return f"{preview.upstream.name} updated to {preview.local.sha[:7]}\n ✓ backup: {backup}"


async def pull_operation(repo: Repository, preview: PullPreview, strategy: PullStrategy) -> OperationPlan:
    if strategy == "reverse-rebase":
        remote, ref = await upstream_push_target(repo, preview)
        if not preview.outgoing:
            raise OperationError("Reverse rebase requires diverged branches.")
        if any(len(commit.parents) > 1 for commit in preview.incoming):
            raise OperationError("The incoming commits include merges. Use merge to preserve their history.")
        commits = tuple(reversed(preview.incoming))
        return OperationPlan(
            "rebase", preview.upstream, preview.local, commits, fast_forward_destination=False,
            push_remote=remote, push_ref=ref,
        )
    await verify_pull(repo, preview)
    tree = await checkout_for(repo, preview.local.ref)
    if tree is not None and not preview.require_current_checkout:
        await require_clean(await operation_checkout(repo, tree.path), "The pull checkout")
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
