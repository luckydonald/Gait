"""Save and restore destination edits around a rebase and fast-forward."""

from pathlib import Path

from gait.core.git.inprogress import detect_operation
from gait.core.git.repo import Repository, Status
from gait.core.operation import OperationError
from gait.core.replay_worktrees import local_name, operation_checkout
from gait.core.shorten import shortest_path
from gait.core.state import DestinationAutostash, OperationState, StateStore


def autostash_message(state: OperationState) -> str:
    return f"gait: rebase+ff autostash {state.operation_id}"


async def find_autostash(repo: Repository, state: OperationState) -> tuple[str, str] | None:
    entries = await repo.git.text("stash", "list", "--format=%gd%x00%H%x00%gs")
    suffix = f": {autostash_message(state)}"
    for line in entries.splitlines():
        ref, sha, message = line.split("\0", 2)
        if message.endswith(suffix):
            return ref, sha
    return None


async def destination_checkout(
    repo: Repository, state: OperationState, path: Path, head: str,
) -> tuple[Repository, Status]:
    checkout = await operation_checkout(repo, path)
    status = await checkout.status(all_untracked=True)
    if status.head != head or status.branch != local_name(state.destination_ref):
        raise OperationError("The fast-forward destination checkout changed.")
    if status.unmerged or await detect_operation(checkout) is not None:
        raise OperationError("Finish the Git operation in the destination checkout before using autostash.")
    return checkout, status


async def capture_autostash(
    repo: Repository, state: OperationState, stash: DestinationAutostash, store: StateStore,
) -> None:
    checkout, status = await destination_checkout(repo, state, stash.path, state.destination_head)
    entry = await find_autostash(repo, state)
    if entry is None and status.dirty:
        await checkout.git.run("stash", "push", "--include-untracked", "-m", autostash_message(state))
        entry = await find_autostash(repo, state)
    if entry is None:
        state.autostash = None
    else:
        stash.sha = entry[1]
    store.save_operation(state)


async def restore_autostash(repo: Repository, state: OperationState, head: str, store: StateStore) -> None:
    stash = state.autostash
    if stash is None or stash.warning:
        return
    try:
        entry = await find_autostash(repo, state)
        if stash.restoring:
            if entry is not None:
                raise OperationError("Automatic restoration was interrupted.")
            return
        if entry is None:
            if stash.sha:
                raise OperationError("The autostash is missing from the stash list.")
            state.autostash = None
            return
        stash.sha = entry[1]
        checkout, status = await destination_checkout(repo, state, stash.path, head)
        if status.dirty:
            raise OperationError("The destination has new local changes.")

        stash.restoring = True
        store.save_operation(state)
        result = await checkout.git.run("stash", "apply", "--index", stash.sha, check=False)
        if result.returncode:
            raise OperationError(result.error_text.strip() or "Git could not apply the autostash.")
        # The stash stack is shared by all worktrees. Look up this operation's entry again after applying.
        if (entry := await find_autostash(repo, state)) and entry[1] == stash.sha:
            dropped = await checkout.git.run("stash", "drop", "--quiet", entry[0], check=False)
            if dropped.returncode:
                stash.warning = f"Changes were restored. Autostash {stash.sha[:12]} remains in the Git stash list."
    except (OSError, RuntimeError) as error:
        path = shortest_path(stash.path)
        identity = stash.sha[:12] or "entry"
        stash.warning = f"Check autostash {identity} in {path}. {error}"
    store.save_operation(state)
