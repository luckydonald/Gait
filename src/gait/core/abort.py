"""Abort a saved Gait operation or an operation started with Git."""

from dataclasses import dataclass
from pathlib import Path

from gait.core.git.inprogress import GitOperation, detect_operation
from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.sequencer import Sequencer
from gait.core.state import OperationState
from gait.core.transfer import abort_transfer


@dataclass(frozen=True, slots=True)
class AbortReport:
    kind: str
    restored: str
    autostash_notice: str = ""

    @classmethod
    def from_state(cls, state: OperationState) -> AbortReport:
        branch = state.branch if state.kind == "rebase" else state.destination
        return cls(state.kind, f"{branch} restored from {state.backup}", state.autostash.notice if state.autostash else "")

    @property
    def message(self) -> str:
        message = f"{self.kind} aborted. {self.restored}."
        return f"{message}\n{self.autostash_notice}" if self.autostash_notice else message


async def find_git_operation(repo: Repository) -> tuple[Path, GitOperation] | None:
    operation = await detect_operation(repo)
    if operation is not None:
        return repo.root, operation
    found: list[tuple[Path, GitOperation]] = []
    for tree in await repo.worktrees():
        if tree.path == repo.root or tree.bare or tree.prunable is not None or not tree.path.is_dir():
            continue
        checkout = await Repository.open(tree.path)
        operation = await detect_operation(checkout)
        if operation is not None:
            found.append((tree.path, operation))
    if len(found) > 1:
        raise OperationError("Several worktrees have Git operations. Run gait abort inside the intended worktree.")
    return found[0] if found else None


async def abort_operation(repo: Repository) -> AbortReport:
    seq = Sequencer(repo)
    state = seq.store.load_operation()
    if state is not None and state.phase != "completed" and not state.adopted:
        return AbortReport.from_state(await abort_transfer(repo) if state.kind == "patch" else await seq.abort())
    with seq.store.operation_lock():
        state = seq.store.load_operation()
        if state is not None and state.phase != "completed" and not state.adopted:
            raise OperationError("A Gait operation started while checking Git state. Run abort again.")
        if state is not None and state.adopted and state.phase != "completed":
            path = state.worktree
            checkout = await Repository.open(path)
            if checkout.common_dir != repo.common_dir:
                raise OperationError("The adopted checkout moved to a different repository.")
            operation = await detect_operation(checkout)
            if operation is not None:
                await checkout.git.run(operation.kind, "--abort")
            seq.store.clear_operation()
            return AbortReport(state.kind, f"Git restored {path.name}")
        previous = await find_git_operation(repo)
        if previous is None:
            raise OperationError("There is no operation in progress.")
        path, operation = previous
        checkout = await Repository.open(path)
        await checkout.git.run(operation.kind, "--abort")
    return AbortReport(operation.kind, f"Git restored {path.name}")
