"""Read and continue operations started by the Git CLI."""

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from gait.core.commit_trailers import TrailerChoice, TrailerReview, review_rejection, settle_trailers
from gait.core.git.inprogress import GitOperation, detect_operation
from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError
from gait.core.memory_markers import MemoryReview, settle_markers
from gait.core.operation import OperationError
from gait.core.replay_worktrees import operation_checkout
from gait.core.settings_sync import SettingsChoice, SettingsReview, settle_settings
from gait.core.state import OperationState, StateStore, atomic_write

HEAD_MARKERS = {
    "rebase": "REBASE_HEAD",
    "merge": "MERGE_HEAD",
    "cherry-pick": "CHERRY_PICK_HEAD",
    "revert": "REVERT_HEAD",
}


def marker_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""


async def adopted_state(repo: Repository, operation: GitOperation) -> OperationState:
    status = await repo.status()
    head = status.head or await repo.resolve("HEAD")
    pending_ref = HEAD_MARKERS[operation.kind]
    try:
        pending = await repo.resolve(pending_ref)
    except CommandError:
        pending = head
    branch = pending[:8]
    destination = status.branch or head[:8]
    dest_tip = head
    commits = [pending]
    index = 0
    if operation.kind == "rebase":
        for directory in (repo.git_dir / "rebase-merge", repo.git_dir / "rebase-apply"):
            onto = marker_text(directory / "onto")
            if not onto:
                continue
            dest_tip = onto
            branch = marker_text(directory / "head-name").removeprefix("refs/heads/") or branch
            refs = [ref for ref in await repo.branches() if ref.sha == onto and ref.name != branch]
            destination = next((ref.name for ref in refs if not ref.remote), onto[:8])
            break
    elif operation.kind == "merge":
        refs = [ref for ref in await repo.branches() if ref.sha == pending and not ref.remote]
        branch = refs[0].name if refs else branch
        commits = [commit.sha for commit in await repo.commits_between(head, pending)]
    return OperationState(
        kind=operation.kind, operation_id=uuid4().hex, worktree=repo.root, branch=branch, destination=destination,
        commits=commits, index=index, phase="conflict", adopted=True, source_head=pending, destination_head=dest_tip,
        step_head=head, fast_forward_destination=False,
    )


async def adopt_operation(repo: Repository, path: Path) -> OperationState:
    store = StateStore(repo)
    with store.operation_lock():
        existing = store.load_operation()
        if existing is not None and existing.phase != "completed":
            if existing.adopted and existing.worktree == path:
                return existing
            raise OperationError("Finish or abort the existing Gait operation first.")
        checkout = await operation_checkout(repo, path)
        operation = await detect_operation(checkout)
        if operation is None:
            raise OperationError("Git no longer has an operation in this checkout.")
        state = await adopted_state(checkout, operation)
        store.save_operation(state)
        return state


@dataclass(frozen=True, slots=True)
class MergeMessage:
    """What `git … --continue` is going to commit, after Gait completed it."""

    text: str = ""
    markers: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    warning: str = ""


async def complete_merge_message(
    repo: Repository, state: OperationState, confirmed: bool, trailer_choice: TrailerChoice | None,
) -> MergeMessage:
    path = repo.git_dir / "MERGE_MSG"
    try:
        message = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return MergeMessage()
    trailers = await settle_trailers(repo, state, state.source_head, message, trailer_choice)
    check = await settle_markers(repo, state, state.source_head, trailers.message, confirmed=confirmed)
    if check.result.message != message:
        atomic_write(path, check.result.message)
    return MergeMessage(check.result.message, check.result.markers, trailers.removed, check.warning)


def record_message(state: OperationState, sha: str, message: MergeMessage) -> None:
    if message.markers:
        state.memory_markers[sha] = list(message.markers)
    if message.removed:
        state.trailers_removed[sha] = list(message.removed)


async def continue_adopted(
    repo: Repository, state: OperationState, settings_choice: SettingsChoice | None = None, *, confirm_memory: bool = False,
    trailer_choice: TrailerChoice | None = None,
) -> OperationState:
    store = StateStore(repo)
    with store.operation_lock():
        current = store.load_operation()
        if current is None or current.operation_id != state.operation_id or not current.adopted:
            raise OperationError("The saved Git operation changed.")
        checkout = await operation_checkout(repo, current.worktree)
        operation = await detect_operation(checkout)
        if (await checkout.status()).unmerged:
            return current
        if operation is not None:
            completed = MergeMessage()
            try:
                settings_warning = await settle_settings(checkout, current, current.source_head, settings_choice)
                pending = current.edits.get("merge" if current.kind == "merge" else current.source_head)
                env = {"GIT_EDITOR": "true", "GIT_SEQUENCE_EDITOR": "true"}
                if pending:
                    if pending.message is not None:
                        message = pending.message if pending.message.endswith("\n") else pending.message + "\n"
                        atomic_write(checkout.git_dir / "MERGE_MSG", message)
                        rebase_message = checkout.git_dir / "rebase-merge" / "message"
                        if rebase_message.is_file():
                            atomic_write(rebase_message, message)
                    values = {
                        "GIT_AUTHOR_NAME": pending.author_name,
                        "GIT_AUTHOR_EMAIL": pending.author_email,
                        "GIT_AUTHOR_DATE": pending.author_date,
                        "GIT_COMMITTER_NAME": pending.committer_name,
                        "GIT_COMMITTER_EMAIL": pending.committer_email,
                        "GIT_COMMITTER_DATE": pending.committer_date,
                    }
                    env.update({key: value for key, value in values.items() if value is not None})
                # `git rebase --continue` doesn't run the commit-msg hook.
                if current.kind != "rebase":
                    completed = await complete_merge_message(checkout, current, confirm_memory, trailer_choice)
            except (SettingsReview, MemoryReview) as error:
                current.last_error = str(error)
                store.save_operation(current)
                raise
            current.last_error = ""
            store.save_operation(current)
            result = await checkout.git.run(
                "-c", "merge.conflictStyle=diff3", operation.kind, "--continue",
                env=env, check=False,
            )
            remaining = await detect_operation(checkout)
            if remaining is not None and remaining.unmerged:
                next_state = await adopted_state(checkout, remaining)
                next_state.operation_id = current.operation_id
                next_state.resolutions = current.resolutions
                next_state.settings_synced = current.settings_synced
                next_state.memory_markers = current.memory_markers
                next_state.trailers_removed = current.trailers_removed
                next_state.trailer_remove_all = current.trailer_remove_all
                record_message(next_state, current.source_head, completed)
                store.save_operation(next_state)
                return next_state
            if result.returncode:
                failure = CommandError(result)
                trailer_warning = ""
                if current.kind != "rebase":
                    try:
                        trailer_warning = await review_rejection(
                            checkout, current, current.source_head, completed.text, failure, more=False,
                        )
                    except TrailerReview as review:
                        current.last_error = str(review)
                        store.save_operation(current)
                        raise
                current.settings_skipped = ""
                store.save_operation(current)
                if warnings := [text for text in (settings_warning, completed.warning, trailer_warning) if text]:
                    raise OperationError("\n".join((str(failure), *warnings)))
                raise failure
            record_message(current, current.source_head, completed)
        current.phase = "completed"
        current.settings_review = ""
        current.settings_skipped = ""
        current.memory_review = ""
        current.memory_confirmed = ""
        current.trailer_review = ""
        current.trailer_confirmed = ""
        current.result_head = await checkout.resolve("HEAD")
        store.save_operation(current)
        return current
