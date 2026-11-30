"""Persist a shell handoff and resume its Git operation."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from gait.core.abort import find_git_operation
from gait.core.adopt import adopt_operation, adopted_state, continue_adopted
from gait.core.commit_trailers import TrailerChoice
from gait.core.conflicts.files import file_digest, file_target, read_image, text_content
from gait.core.conflicts.parse import OPEN, parse_conflicts
from gait.core.conflicts.session import stage_external_resolutions
from gait.core.editing.commit_msg import message_defaults, parse_message, render_message
from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.replay_apply import MERGE_MESSAGE
from gait.core.replay_worktrees import operation_checkout
from gait.core.sequencer import RunControl, Sequencer
from gait.core.settings_sync import SettingsChoice
from gait.core.state import OperationState, StateStore, atomic_write
from gait.core.transfer import advance_transfer, transfer_source


class NoOperation(OperationError):
    pass


@dataclass(frozen=True, slots=True)
class Unresolved:
    path: Path
    line: int | None
    marker: str
    hunks: int


@dataclass(frozen=True, slots=True)
class ContinueResult:
    before: OperationState
    after: OperationState
    subject: str
    unresolved: tuple[Unresolved, ...]


def pending_sha(state: OperationState) -> str:
    if state.kind == "merge":
        return state.source_head if state.index == 0 else ""
    if state.index < len(state.commits):
        return state.commits[state.index]
    return state.source_head if state.adopted else ""


def edit_key(state: OperationState) -> str:
    return MERGE_MESSAGE if state.kind == "merge" else pending_sha(state)


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


async def operation_repo(repo: Repository, state: OperationState) -> Repository:
    if state.worktree.is_dir():
        return await operation_checkout(repo, state.worktree)
    return repo


async def list_unresolved(repo: Repository) -> tuple[Unresolved, ...]:
    entries: list[Unresolved] = []
    for path in (await repo.status()).unmerged:
        try:
            text = text_content(read_image(file_target(repo, path))) or ""
        except (OSError, OperationError):
            text = ""
        marker = next(((index, line) for index, line in enumerate(text.splitlines(), 1) if OPEN.match(line)), None)
        entries.append(Unresolved(path, marker[0] if marker else None, marker[1] if marker else "", len(parse_conflicts(text).hunks)))
    return tuple(entries)


async def files_digest(repo: Repository) -> dict[str, str]:
    result: dict[str, str] = {}
    for entry in (await repo.status()).entries:
        try:
            value = file_digest(repo, entry.path)
        except (OSError, OperationError):
            value = f"{entry.index}/{entry.worktree}"
        result[entry.path.as_posix()] = value
    return result


async def prepare_handoff(repo: Repository, *, now: datetime | None = None) -> tuple[OperationState, tuple[Unresolved, ...]]:
    store = StateStore(repo)
    with store.operation_lock():
        state = store.load_operation()
        if state is None or state.phase == "completed":
            raise NoOperation("No operation is in progress.")
        checkout = await operation_repo(repo, state)
        state.paused_at = (now or datetime.now().astimezone()).isoformat()
        state.pause_files = await files_digest(checkout)
        sha = pending_sha(state)
        if sha:
            merge = state.kind == "merge"
            message = f"Merge branch ‘{state.branch}’ into {state.destination}" if merge else ""
            draft = await message_defaults(await transfer_source(checkout, state), None if merge else sha, message, state.edits.get(edit_key(state)))
            context = (f"{state.kind.capitalize()} {state.branch} → {state.destination}", f"Pending commit {sha}")
            if state.draft_step != sha or not store.message_path.is_file():
                content = render_message(draft, context)
                atomic_write(store.message_path, content)
                state.draft_digest = digest(content.encode("utf-8"))
                state.draft_step = sha
        else:
            state.draft_step = ""
            state.draft_digest = ""
            store.message_path.unlink(missing_ok=True)
        store.save_operation(state)
        return state, await list_unresolved(checkout)


async def read_status(repo: Repository) -> tuple[OperationState | None, tuple[Unresolved, ...]]:
    state = StateStore(repo).load_operation()
    if state is not None and state.phase != "completed":
        return state, await list_unresolved(await operation_repo(repo, state))
    external = await find_git_operation(repo)
    if external is not None:
        checkout = await operation_checkout(repo, external[0])
        return await adopted_state(checkout, external[1]), await list_unresolved(checkout)
    return state, ()


async def continue_operation(
    repo: Repository, settings_choice: SettingsChoice | None = None, *, confirm_memory: bool = False,
    trailer_choice: TrailerChoice | None = None,
) -> ContinueResult:
    store = StateStore(repo)
    state = store.load_operation()
    if state is None or state.phase == "completed":
        external = await find_git_operation(repo)
        if external:
            state = await adopt_operation(repo, external[0])
        elif state is None:
            raise NoOperation("No operation is in progress.")
        else:
            return ContinueResult(state, state, "", ())
    before = state.model_copy(deep=True)
    checkout = await operation_repo(repo, state)
    sha = pending_sha(state)
    subject = ""
    if sha and state.kind != "merge":
        source = await transfer_source(checkout, state)
        subject = (await source.log(sha, 1))[0].subject
    with store.operation_lock():
        current = store.load_operation()
        if current is None or current.operation_id != state.operation_id or current.index != state.index or current.phase != state.phase:
            raise OperationError("The operation changed while checking its checkpoint. Run gait continue again.")
        state = current
        if sha and state.draft_step == sha and store.message_path.is_file():
            data = store.message_path.read_bytes()
            if digest(data) != state.draft_digest:
                state.edits[edit_key(state)] = parse_message(data.decode("utf-8"))
                state.draft_digest = digest(data)
                store.save_operation(state)
        if state.phase == "conflict":
            await stage_external_resolutions(checkout)
    if state.kind == "patch":
        after = await advance_transfer(repo)
    elif state.adopted:
        after = await continue_adopted(
            repo, state, settings_choice, confirm_memory=confirm_memory, trailer_choice=trailer_choice,
        )
    else:
        control = RunControl(settings_choice=settings_choice, confirm_memory=confirm_memory, trailer_choice=trailer_choice)
        after = await Sequencer(repo).advance(control, resume=True)
    unresolved = await list_unresolved(await operation_repo(repo, after)) if after.phase == "conflict" else ()
    return ContinueResult(before, after, subject, unresolved)
