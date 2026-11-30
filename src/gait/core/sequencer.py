"""Checkpointed rebase, merge, and cherry-pick operations with shared local state."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from gait.core.backup import create_backup_tag
from gait.core.commit_trailers import TrailerChoice, review_rejection, settle_trailers
from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError
from gait.core.memory_markers import settle_markers
from gait.core.operation import OperationError, OperationPlan
from gait.core.replay_apply import apply_step, commit_message, commit_step, retry_prompts
from gait.core.replay_autostash import capture_autostash, restore_autostash
from gait.core.replay_worktrees import (
    FAST_FORWARD_DESTINATION,
    DestinationMoved,
    attach_or_remove,
    checkout_for,
    fast_forward,
    finish_destination_tip,
    move_ref,
    operation_checkout,
    prepare_checkout,
    require_clean,
    restore_checkout,
    restore_destination,
)
from gait.core.settings_sync import SettingsChoice, settle_settings
from gait.core.shorten import shortest_path
from gait.core.state import CommitEdit, DestinationAutostash, OperationState, StateStore


@dataclass(slots=True)
class RunControl:
    pause_after_commit: bool = False
    notify: Callable[[OperationState], None] | None = field(default=None)
    settings_choice: SettingsChoice | None = None
    confirm_memory: bool = False
    trailer_choice: TrailerChoice | None = None


class Sequencer:
    def __init__(self, repo: Repository) -> None:
        self.repo = repo
        self.store = StateStore(repo)

    async def start(
        self, plan: OperationPlan, edits: dict[str, CommitEdit] | None = None, *, autostash: Path | None = None,
    ) -> OperationState:
        with self.store.operation_lock():
            existing = self.store.load_operation()
            if existing is not None and existing.phase != "completed":
                raise OperationError("Finish or abort the operation already in progress.")
            for branch in (plan.source, plan.destination):
                if await self.repo.resolve(branch.ref) != branch.sha:
                    raise OperationError(f"{branch.name} changed since preview. Open the preview again.")

            checkout_ref = plan.source.ref if plan.kind == "rebase" else plan.destination.ref
            tree = await checkout_for(self.repo, checkout_ref)
            temporary = tree is None
            worktree = self.store.directory / "wt" / uuid4().hex if tree is None else tree.path
            if tree is not None:
                checkout = await operation_checkout(self.repo, worktree)
                await require_clean(checkout, "The replay checkout")
            if autostash is not None and (plan.kind != "rebase" or not plan.fast_forward_destination):
                raise OperationError("Destination autostash requires a rebase and fast-forward.")
            if plan.kind == "rebase" and plan.fast_forward_destination:
                destination = await checkout_for(self.repo, plan.destination.ref)
                if autostash is not None:
                    if destination is None or destination.path != autostash:
                        raise OperationError("The fast-forward destination checkout changed.")
                elif destination is not None:
                    checkout = await operation_checkout(self.repo, destination.path)
                    await require_clean(checkout, FAST_FORWARD_DESTINATION)
            backup_sha = plan.source.sha if plan.kind == "rebase" else plan.destination.sha
            backup = await create_backup_tag(self.repo, backup_sha)
            state = OperationState(
                kind=plan.kind, operation_id=uuid4().hex, worktree=worktree, branch=plan.source.name, destination=plan.destination.name,
                commits=[commit.sha for commit in plan.commits], mode=plan.mode, source_ref=plan.source.ref,
                destination_ref=plan.destination.ref, source_head=plan.source.sha, destination_head=plan.destination.sha,
                checkout_ref=checkout_ref, backup=backup, temporary=temporary, edits=edits or {},
                fast_forward_destination=plan.fast_forward_destination, push_remote=plan.push_remote, push_ref=plan.push_ref,
                autostash=DestinationAutostash(path=autostash) if autostash else None,
            )
            self.store.save_operation(state)
            return state

    def active_state(self) -> OperationState:
        state = self.store.load_operation()
        if state is None:
            raise OperationError("There is no Gait operation in progress.")
        if not state.source_head or not state.destination_head or not state.checkout_ref:
            raise OperationError("The saved operation has incomplete replay data.")
        return state

    def save(self, state: OperationState, control: RunControl) -> None:
        self.store.save_operation(state)
        if control.notify:
            control.notify(state.model_copy(deep=True))

    async def advance(
        self, control: RunControl | None = None, *, resume: bool = False, autostash: Path | None = None,
    ) -> OperationState:
        control = control or RunControl()
        with self.store.operation_lock():
            state = self.active_state()
            state.last_error = ""
            try:
                if autostash is not None:
                    if (state.kind != "rebase" or not state.fast_forward_destination
                            or state.phase != "finishing" or state.autostash is not None):
                        raise OperationError("Destination autostash is unavailable for this checkpoint.")
                    state.autostash = DestinationAutostash(path=autostash)
                    self.store.save_operation(state)
                return await self.run(state, control, resume=resume)
            except Exception as error:
                state.last_error = str(error)
                self.save(state, control)
                raise

    async def run(self, state: OperationState, control: RunControl, *, resume: bool) -> OperationState:
        if state.phase == "completed" or (state.phase == "paused" and not resume):
            return state
        if state.phase == "finishing":
            return await self.finish(state, control)
        if (stash := state.autostash) is not None and not stash.sha:
            await capture_autostash(self.repo, state, stash, self.store)
        if state.phase == "setup":
            if stash is not None:
                destination = await operation_checkout(self.repo, stash.path)
                await require_clean(destination, FAST_FORWARD_DESTINATION)
            checkout = await prepare_checkout(self.repo, state)
            state.phase = "ready"
            self.save(state, control)
        else:
            checkout = await operation_checkout(self.repo, state.worktree)

        if state.phase == "paused":
            state.phase = "ready"
            self.save(state, control)

        total = 1 if state.kind == "merge" else len(state.commits)
        while state.index < total:
            sha = state.source_head if state.kind == "merge" else state.commits[state.index]
            if not await self.run_step(checkout, state, sha, control):
                return state
        state.result_head = await checkout.resolve("HEAD")
        state.phase = "finishing"
        self.save(state, control)
        return await self.finish(state, control)

    async def run_step(self, checkout: Repository, state: OperationState, sha: str, control: RunControl) -> bool:
        if state.phase == "ready":
            await require_clean(checkout, "The replay checkout")
            state.step_head = await checkout.resolve("HEAD")
            state.phase = "applying"
            self.save(state, control)
        if state.phase == "applying":
            if await checkout.resolve("HEAD") != state.step_head:
                raise OperationError("HEAD changed while the patch was being applied.")
            paths, notes = await apply_step(checkout, state, sha)
            if notes:
                state.prompt_notes.setdefault(sha, {}).update(notes)
            if paths:
                state.phase = "conflict"
                if sha not in state.manual_conflicts:
                    state.manual_conflicts.append(sha)
                self.save(state, control)
                return False
            state.phase = "committing"
            self.save(state, control)
        elif state.phase == "conflict":
            await retry_prompts(checkout, state, sha)
            if (await checkout.status()).unmerged:
                self.save(state, control)
                return False
            state.phase = "committing"
            self.save(state, control)
        await self.complete_step(checkout, state, sha, control)
        return state.phase != "paused"

    async def complete_step(self, checkout: Repository, state: OperationState, sha: str, control: RunControl) -> None:
        head = await checkout.resolve("HEAD")
        if head == state.step_head:
            settings_warning = await settle_settings(checkout, state, sha, control.settings_choice)
            message = await commit_message(checkout, state, sha)
            trailers = await settle_trailers(checkout, state, sha, message, control.trailer_choice)
            memory = await settle_markers(checkout, state, sha, trailers.message, confirmed=control.confirm_memory)
            state.step_tree = (await checkout.git.text("write-tree")).strip()
            self.save(state, control)
            try:
                head = await commit_step(checkout, state, sha, memory.result.message)
            except CommandError as error:
                # A trailer review keeps the settings answer, as the retry only changes the message.
                trailer_warning = await review_rejection(
                    checkout, state, sha, memory.result.message, error,
                    more=state.kind != "merge" and state.index + 1 < len(state.commits),
                )
                state.settings_skipped = ""
                warnings = [text for text in (settings_warning, memory.warning, trailer_warning) if text]
                if not warnings:
                    raise
                raise OperationError("\n".join((str(error), *warnings))) from error
            if memory.result.markers:
                state.memory_markers[sha] = list(memory.result.markers)
            if trailers.removed:
                state.trailers_removed[sha] = list(trailers.removed)
        else:
            commit = (await checkout.log(head, 1))[0]
            tree = (await checkout.git.text("rev-parse", f"{head}^{{tree}}")).strip()
            parents = (state.step_head, state.source_head) if state.kind == "merge" else (state.step_head,)
            if commit.parents != parents or not state.step_tree or tree != state.step_tree:
                raise OperationError("HEAD changed outside the saved replay step.")
        state.replayed[sha] = head
        state.index += 1
        state.step_head = ""
        state.step_tree = ""
        state.settings_review = ""
        state.settings_skipped = ""
        state.memory_review = ""
        state.memory_confirmed = ""
        state.trailer_review = ""
        state.trailer_confirmed = ""
        state.phase = "paused" if control.pause_after_commit else "ready"
        self.save(state, control)

    async def finish(self, state: OperationState, control: RunControl) -> OperationState:
        destination_tip = None
        if state.kind == "rebase" and state.fast_forward_destination:
            destination_tip = await finish_destination_tip(self.repo, state)
            if destination_tip == state.destination_head and (stash := state.autostash) is not None and not stash.sha:
                await capture_autostash(self.repo, state, stash, self.store)
        checkout = None
        if state.worktree.exists():
            checkout = await operation_checkout(self.repo, state.worktree)
            if await checkout.resolve("HEAD") != state.result_head:
                raise OperationError("HEAD changed before Gait could finish the operation.")
        elif not state.temporary:
            raise OperationError("The operation checkout is missing.")
        old = state.source_head if state.kind == "rebase" else state.destination_head
        assigned = await checkout_for(self.repo, state.checkout_ref)
        if assigned is not None and assigned.path != state.worktree:
            raise OperationError(f"The replay branch is now checked out at {shortest_path(assigned.path)}.")
        if state.push_remote:
            # Keep the rebased tip reachable for the push after removing the temporary worktree.
            await create_backup_tag(self.repo, state.result_head)
        else:
            await move_ref(self.repo, state.checkout_ref, old, state.result_head)
        if destination_tip in {state.destination_head, state.result_head}:
            await fast_forward(self.repo, state.destination_ref, state.destination_head, state.result_head)
            destination_tip = state.result_head
            state.destination_moved = True
            self.save(state, control)
        if checkout is not None:
            await attach_or_remove(self.repo, state, checkout)
        await restore_autostash(self.repo, state, destination_tip or state.result_head, self.store)
        state.phase = "completed"
        self.save(state, control)
        return state

    async def restack(self) -> OperationState:
        with self.store.operation_lock():
            state = self.store.load_operation()
            if state is None or state.phase != "finishing" or state.kind != "rebase" or not state.fast_forward_destination:
                raise OperationError("There is nothing to replay onto a moved destination.")
            try:
                await finish_destination_tip(self.repo, state)
            except DestinationMoved as moved:
                tip = moved.new_tip
            else:
                raise OperationError("There is nothing to replay onto a moved destination.")

            checkout = await operation_checkout(self.repo, state.worktree)
            await require_clean(checkout, "The replay checkout")
            status = await checkout.status()
            if status.branch is not None or status.head not in {state.result_head, tip}:
                raise OperationError("The replay checkout changed before Gait could replay onto the moved destination.")
            commits = [state.replayed[sha] for sha in state.commits]
            edits = {state.replayed[sha]: edit for sha, edit in state.edits.items() if sha in state.replayed}
            source_tip = await self.repo.resolve(state.checkout_ref)
            if source_tip not in {state.source_head, state.result_head}:
                raise OperationError(f"{state.branch} changed outside Gait. Restore its original tip to continue.")
            await create_backup_tag(self.repo, state.result_head)
            if source_tip != state.source_head:
                assigned = await checkout_for(self.repo, state.checkout_ref)
                if assigned is not None:
                    raise OperationError(f"The replay branch is now checked out at {shortest_path(assigned.path)}.")
                await move_ref(self.repo, state.checkout_ref, state.result_head, state.source_head)
            if status.head != tip:
                await checkout.git.run("switch", "--detach", tip)

            state.commits = commits
            state.edits = edits
            state.destination_head = tip
            state.destination_moved = False
            state.index = 0
            state.replayed.clear()
            state.result_head = ""
            state.draft_step = ""
            state.draft_digest = ""
            state.paused_at = ""
            state.pause_files.clear()
            state.settings_synced.clear()
            state.settings_review = ""
            state.settings_skipped = ""
            state.memory_markers.clear()
            state.memory_review = ""
            state.memory_confirmed = ""
            state.trailers_removed.clear()
            state.trailer_review = ""
            state.trailer_confirmed = ""
            state.last_error = ""
            state.phase = "ready"
            self.store.save_operation(state)
            return state

    async def abort(self) -> OperationState:
        with self.store.operation_lock():
            state = self.active_state()
            if state.phase == "completed":
                raise OperationError("The operation is already complete.")
            await restore_destination(self.repo, state)
            await restore_checkout(self.repo, state, preserve_ref=bool(state.push_remote))
            await restore_autostash(self.repo, state, state.destination_head, self.store)
            self.store.clear_operation()
            return state

    async def conflicts(self, state: OperationState) -> tuple[Path, ...]:
        checkout = await operation_checkout(self.repo, state.worktree)
        return (await checkout.status()).unmerged
