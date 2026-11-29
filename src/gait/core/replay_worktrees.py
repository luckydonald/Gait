"""Worktree preparation and guarded ref updates for the Gait sequencer."""

from pathlib import Path

from gait.core.git.inprogress import detect_operation
from gait.core.git.repo import Repository, Worktree
from gait.core.git.runner import CommandError
from gait.core.operation import OperationError
from gait.core.shorten import shortest_path
from gait.core.state import OperationState

FAST_FORWARD_DESTINATION = "The fast-forward destination"


class DirtyCheckout(OperationError):
    def __init__(self, repo: Repository, description: str) -> None:
        super().__init__(f"{description} has uncommitted changes at {shortest_path(repo.root)}.")
        self.repo = repo
        self.description = description


class DestinationMoved(OperationError):
    def __init__(self, destination: str, old_tip: str, new_tip: str, count: int) -> None:
        commits = "commit" if count == 1 else "commits"
        super().__init__(
            f"{destination} changed since Gait started ({old_tip[:8]} → {new_tip[:8]}, {count} new {commits})."
        )
        self.old_tip = old_tip
        self.new_tip = new_tip
        self.count = count


async def is_ancestor(repo: Repository, ancestor: str, tip: str) -> bool:
    result = await repo.git.run("merge-base", "--is-ancestor", ancestor, tip, check=False)
    if result.returncode not in {0, 1}:
        raise CommandError(result)
    return result.returncode == 0


async def finish_destination_tip(repo: Repository, state: OperationState) -> str:
    tip = await repo.resolve(state.destination_ref)
    if tip in {state.destination_head, state.result_head} or await is_ancestor(repo, state.result_head, tip):
        return tip
    if await is_ancestor(repo, state.destination_head, tip):
        count = int(await repo.git.text("rev-list", "--count", f"{state.destination_head}..{tip}"))
        raise DestinationMoved(state.destination, state.destination_head, tip, count)
    raise OperationError(f"{state.destination} changed since Gait started. Its history was rewritten. Run gait abort.")


async def checkout_for(repo: Repository, ref: str) -> Worktree | None:
    return next((tree for tree in await repo.worktrees() if tree.ref == ref), None)


async def require_clean(repo: Repository, description: str) -> None:
    if (await repo.status()).dirty:
        raise DirtyCheckout(repo, description)
    if await detect_operation(repo) is not None:
        raise OperationError(f"{description} already has a Git operation in progress.")


def local_name(ref: str) -> str:
    if not ref.startswith("refs/heads/"):
        raise OperationError(f"{ref} is not a local branch.")
    return ref.removeprefix("refs/heads/")


async def prepare_checkout(repo: Repository, state: OperationState) -> Repository:
    if state.temporary and not state.worktree.exists():
        state.worktree.parent.mkdir(parents=True, exist_ok=True)
        await repo.git.run("worktree", "add", "--detach", "--", str(state.worktree), state.destination_head)
    checkout = await operation_checkout(repo, state.worktree)
    await require_clean(checkout, "The replay checkout")
    current = await checkout.status()
    original_tip = state.source_head if state.kind == "rebase" else state.destination_head
    if current.branch is not None:
        if current.branch != local_name(state.checkout_ref) or current.head != original_tip:
            raise OperationError(f"The replay checkout changed before Gait could start at {state.worktree}.")
        await checkout.git.run("switch", "--detach", state.destination_head)
    elif current.head != state.destination_head:
        raise OperationError(f"The replay checkout does not point to {state.destination_head[:8]}.")
    return checkout


async def operation_checkout(repo: Repository, path: Path) -> Repository:
    checkout = await Repository.open(path)
    if checkout.root != path or checkout.common_dir != repo.common_dir:
        raise OperationError(f"{path} is no longer this operation's checkout.")
    return checkout


async def move_ref(repo: Repository, ref: str, old: str, new: str) -> None:
    current = await repo.resolve(ref)
    if current == new:
        return
    if current != old:
        raise OperationError(f"{ref} changed from {old[:8]} to {current[:8]} during the operation.")
    await repo.git.run("update-ref", "-m", "gait: replay", ref, new, old)


async def fast_forward(repo: Repository, ref: str, old: str, new: str) -> None:
    current = await repo.resolve(ref)
    if current == new:
        return
    if current != old:
        raise OperationError(f"{local_name(ref)} changed since Gait started.")
    tree = await checkout_for(repo, ref)
    if tree is None:
        if not await is_ancestor(repo, old, new):
            raise OperationError(f"{local_name(ref)} cannot fast-forward to {new[:8]}.")
        await move_ref(repo, ref, old, new)
        return
    destination = await operation_checkout(repo, tree.path)
    await require_clean(destination, FAST_FORWARD_DESTINATION)
    status = await destination.status()
    if status.head != old or status.branch != local_name(ref):
        raise OperationError("The destination checkout changed before the fast-forward.")
    await destination.git.run("merge", "--ff-only", new)


async def attach_or_remove(repo: Repository, state: OperationState, checkout: Repository) -> None:
    if state.temporary:
        await repo.git.run("worktree", "remove", "--", str(checkout.root))
    elif (await checkout.status()).branch is None:
        await checkout.git.run("switch", "--no-guess", "--", local_name(state.checkout_ref))


async def restore_destination(repo: Repository, state: OperationState) -> None:
    if state.kind != "rebase" or not state.fast_forward_destination or not state.result_head:
        return
    current = await repo.resolve(state.destination_ref)
    if current == state.destination_head:
        return
    if current != state.result_head and not state.destination_moved:
        return
    if current != state.result_head:
        raise OperationError(f"{state.destination} changed outside Gait and cannot be restored automatically.")
    tree = await checkout_for(repo, state.destination_ref)
    if tree is None:
        await move_ref(repo, state.destination_ref, state.result_head, state.destination_head)
    else:
        destination = await operation_checkout(repo, tree.path)
        await require_clean(destination, FAST_FORWARD_DESTINATION)
        await destination.git.run("reset", "--keep", state.destination_head)


async def restore_checkout(repo: Repository, state: OperationState, *, preserve_ref: bool = False) -> None:
    original = state.source_head if state.kind == "rebase" else state.destination_head
    current = original if preserve_ref else await repo.resolve(state.checkout_ref)
    if current not in {original, state.result_head}:
        raise OperationError(f"{state.checkout_ref} changed outside Gait and cannot be restored automatically.")

    checkout = await operation_checkout(repo, state.worktree) if state.worktree.exists() else None
    if checkout is None and not state.temporary:
        raise OperationError(f"The operation checkout is missing at {state.worktree}.")
    if checkout is not None:
        status = await checkout.status()
        if status.branch is not None:
            if status.branch != local_name(state.checkout_ref):
                raise OperationError(f"The operation checkout is now on {status.branch}.")
            if current != original:
                await require_clean(checkout, "The replay checkout")
                await checkout.git.run("reset", "--keep", original)
            return

    if current != original:
        assigned = await checkout_for(repo, state.checkout_ref)
        if assigned is not None:
            raise OperationError(f"The replay branch is now checked out at {shortest_path(assigned.path)}.")
        await move_ref(repo, state.checkout_ref, current, original)
    if checkout is None:
        return
    if state.temporary:
        await repo.git.run("worktree", "remove", "--force", "--", str(state.worktree))
    else:
        await checkout.git.run("reset", "--hard", original)
        await checkout.git.run("switch", "--no-guess", "--", local_name(state.checkout_ref))
