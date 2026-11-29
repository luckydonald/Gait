"""Rewrite commit messages while preserving the tree and parent graph."""

import asyncio

from gait.core.backup import create_backup_tag
from gait.core.git.repo import Branch, Repository
from gait.core.operation import OperationError
from gait.core.replay_worktrees import operation_checkout, require_clean
from gait.core.state import StateStore


async def full_message(repo: Repository, sha: str) -> str:
    return await repo.git.text("show", "-s", "--format=format:%B", sha, "--")


async def pushed_commits(repo: Repository, shas: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    result: dict[str, tuple[str, ...]] = {}
    for sha in shas:
        refs = await repo.git.text("for-each-ref", "--format=%(refname:short)", "--contains", sha, "refs/remotes/")
        if refs:
            result[sha] = tuple(refs.splitlines())
    return result


async def rename_commits(repo: Repository, branch: Branch, edits: dict[str, str]) -> tuple[str, str]:
    store = StateStore(repo)
    with store.operation_lock():
        state = store.load_operation()
        if state is not None and state.phase != "completed":
            raise OperationError("Finish or abort the active operation first.")
        if branch.remote or await repo.resolve(branch.ref) != branch.sha:
            raise OperationError("The selected branch moved. Reopen the commit list.")
        history = await repo.read_log("--reverse", "--topo-order", branch.sha)
        if edits.keys() - {commit.sha for commit in history}:
            raise OperationError("A selected commit is outside the branch.")
        for tree in await repo.worktrees():
            if tree.ref == branch.ref:
                checkout = await operation_checkout(repo, tree.path)
                await require_clean(checkout, "The branch worktree")

        backup = await create_backup_tag(repo, branch.sha)
        changed: dict[str, str] = {}
        for commit in history:
            parents = tuple(changed.get(sha, sha) for sha in commit.parents)
            if parents == commit.parents and commit.sha not in edits:
                continue
            metadata, original, tree = await asyncio.gather(
                repo.git.text("show", "-s", "--format=format:%cn%x00%ce%x00%cI", commit.sha, "--"),
                full_message(repo, commit.sha),
                repo.resolve_tree(commit.sha),
            )
            committer, email, date = metadata.split("\0")
            env = {
                "GIT_AUTHOR_NAME": commit.author, "GIT_AUTHOR_EMAIL": commit.email,
                "GIT_AUTHOR_DATE": commit.authored_at, "GIT_COMMITTER_NAME": committer,
                "GIT_COMMITTER_EMAIL": email, "GIT_COMMITTER_DATE": date,
            }
            message = edits.get(commit.sha, original)
            if message and not message.endswith("\n"):
                message += "\n"
            parent_args = tuple(value for parent in parents for value in ("-p", parent))
            result = await repo.git.run(
                "commit-tree", tree, *parent_args, input_data=message.encode("utf-8", "surrogateescape"), env=env,
            )
            changed[commit.sha] = result.text.strip()
        tip = changed.get(branch.sha, branch.sha)
        if tip != branch.sha:
            await repo.git.run("update-ref", "-m", "gait: rename commit messages", branch.ref, tip, branch.sha)
        return tip, backup


async def initial_messages(repo: Repository, shas: tuple[str, ...]) -> dict[str, str]:
    messages = [await full_message(repo, sha) for sha in shas]
    return dict(zip(shas, messages, strict=True))
