"""Patch transfer between repositories and into remote-tracking branches."""

from pathlib import Path
from shutil import rmtree
from uuid import uuid4

from gait.core.backup import create_backup_tag
from gait.core.git.repo import Branch, Commit, Repository
from gait.core.git.runner import CommandError, run_command
from gait.core.operation import OperationError
from gait.core.replay_apply import auto_resolve_prompts, retry_prompts
from gait.core.replay_worktrees import checkout_for, operation_checkout, require_clean
from gait.core.sequencer import RunControl
from gait.core.state import ConflictMode, OperationState, StateStore, atomic_write


async def transfer_source(repo: Repository, state: OperationState) -> Repository:
    return await Repository.open(state.patch_source) if state.patch_source else repo


async def clone_target(repo: Repository, url: str) -> Repository:
    target = StateStore(repo).directory / "targets" / uuid4().hex
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        await run_command("git", "clone", "--", url, str(target), cwd=repo.root)
        return await Repository.open(target)
    except BaseException:
        if target.is_dir():
            rmtree(target)
        raise


async def import_base_blobs(source: Repository, target: Repository, sha: str) -> None:
    raw = await source.git.text("diff-tree", "--root", "-r", "--no-commit-id", "--raw", "--no-abbrev", "--no-renames", "-z", sha, "--")
    fields = raw.rstrip("\0").split("\0")
    for record in fields[::2]:
        if not record.startswith(":"):
            continue
        mode, _, old, _, _ = record[1:].split()
        if mode not in {"100644", "100755", "120000"}:
            continue
        exists = await target.git.run("cat-file", "-e", old, check=False)
        if exists.returncode:
            body = (await source.git.run("cat-file", "blob", old)).stdout
            stored = (await target.git.run("hash-object", "-w", "--stdin", input_data=body)).text.strip()
            if stored != old:
                raise OperationError("The target and source use different Git object formats.")


async def start_transfer(
    source: Repository, target: Repository, source_name: str, branch: Branch,
    commits: tuple[Commit, ...], mode: ConflictMode, *, ask_to_push: bool,
) -> OperationState:
    if not commits or any(len(commit.parents) > 1 for commit in commits):
        raise OperationError("Select non-merge commits for a patch transfer.")
    if len({commit.sha for commit in commits}) != len(commits):
        raise OperationError("Each commit can be selected only once.")
    store = StateStore(target)
    with store.operation_lock():
        current = store.load_operation()
        if current is not None and current.phase != "completed":
            raise OperationError("Finish or abort the operation in the target repository first.")
        if await target.resolve(branch.ref) != branch.sha:
            raise OperationError("The target branch changed. Select it again.")
        tree = await checkout_for(target, branch.ref)
        if tree:
            await require_clean(await operation_checkout(target, tree.path), "The target branch")
        operation_id = uuid4().hex
        patch_directory = store.directory / "patches" / operation_id
        patch_directory.mkdir(parents=True)
        patch_paths: list[Path] = []
        try:
            for index, commit in enumerate(commits, 1):
                await import_base_blobs(source, target, commit.sha)
                result = await source.git.run("format-patch", "-1", "--stdout", "--binary", "--full-index", commit.sha, "--")
                if not result.stdout:
                    raise OperationError(f"Git did not produce a patch for {commit.short}.")
                path = patch_directory / f"{index:04d}.patch"
                path.write_bytes(result.stdout)
                patch_paths.append(path)
            backup = await create_backup_tag(target, branch.sha)
            push_remote = push_ref = ""
            checkout_ref = branch.ref
            if branch.remote:
                remotes = sorted(await target.remotes(), key=lambda item: len(item.name), reverse=True)
                remote = next((item for item in remotes if branch.name.startswith(item.name + "/")), None)
                if remote is None:
                    raise OperationError("No configured remote owns the selected tracking branch.")
                push_remote = remote.name
                push_ref = "refs/heads/" + branch.name.removeprefix(remote.name + "/")
                checkout_ref = "refs/heads/gait/patch-" + operation_id[:12]
            path = tree.path if tree else store.directory / "wt" / operation_id
            state = OperationState(
                kind="patch", operation_id=operation_id, worktree=path, branch=source_name, destination=branch.name,
                commits=[commit.sha for commit in commits], source_head=commits[-1].sha, destination_head=branch.sha,
                destination_ref=branch.ref, checkout_ref=checkout_ref, backup=backup, mode=mode, phase="setup",
                temporary=tree is None, patch_source=source.root, patch_paths=patch_paths,
                push_remote=push_remote, push_ref=push_ref, ask_to_push=ask_to_push and bool(push_remote),
            )
            store.save_operation(state)
            return state
        except BaseException:
            rmtree(patch_directory)
            raise


async def patch_checkout(repo: Repository, state: OperationState) -> Repository:
    if state.phase == "setup" and state.temporary and not state.worktree.exists():
        state.worktree.parent.mkdir(parents=True, exist_ok=True)
        name = state.checkout_ref.removeprefix("refs/heads/")
        if state.push_remote:
            existing = await repo.git.run("show-ref", "--verify", "--quiet", state.checkout_ref, check=False)
            if existing.returncode:
                await repo.git.run("branch", "--", name, state.destination_head)
        await repo.git.run("worktree", "add", "--", str(state.worktree), name)
    checkout = await operation_checkout(repo, state.worktree)
    if (await checkout.status()).branch != state.checkout_ref.removeprefix("refs/heads/"):
        raise OperationError("The patch checkout is no longer on the selected branch.")
    return checkout


async def advance_transfer(repo: Repository, control: RunControl | None = None) -> OperationState:
    store = StateStore(repo)
    control = control or RunControl()
    with store.operation_lock():
        state = store.load_operation()
        if state is None or state.kind != "patch":
            raise OperationError("No patch transfer is in progress.")
        if state.phase == "completed":
            return state
        if state.phase == "finishing":
            return await finish_transfer(repo, store, state, control)
        worktree = await patch_checkout(repo, state)
        if state.phase == "setup":
            if await worktree.resolve("HEAD") != state.destination_head:
                raise OperationError("The target branch changed before the patch transfer could start.")
            state.phase = "ready"
            checkpoint(store, state, control)
        source = await transfer_source(repo, state)
        while state.index < len(state.commits):
            sha = state.commits[state.index]
            head = await worktree.resolve("HEAD")
            if state.phase == "conflict":
                await retry_prompts(worktree, state, sha)
                if (await worktree.status()).unmerged:
                    checkpoint(store, state, control)
                    return state
            applying = (worktree.git_dir / "rebase-apply" / "applying").exists()
            if (state.phase in {"applying", "conflict"} and not applying and state.step_head and head != state.step_head):
                commit = (await worktree.log(head, 1))[0]
                if commit.parents != (state.step_head,):
                    raise OperationError("The patch checkout advanced outside this operation.")
            else:
                if not applying:
                    await require_clean(worktree, "The patch checkout")
                    expected = state.replayed[state.commits[state.index - 1]] if state.index else state.destination_head
                    if head != expected:
                        raise OperationError("The patch branch advanced outside this operation.")
                    state.step_head = head
                    state.phase = "applying"
                    checkpoint(store, state, control)
                args = ("--continue",) if applying else ("-3", "--", str(state.patch_paths[state.index]))
                date = (await source.git.text("show", "-s", "--format=%cI", sha, "--")).strip()
                env = {"GIT_COMMITTER_DATE": date}
                edit = state.edits.get(sha)
                if applying and edit and edit.message is not None:
                    atomic_write(worktree.git_dir / "rebase-apply" / "final-commit", edit.message.rstrip("\n") + "\n")
                result = await worktree.git.run("-c", "merge.conflictStyle=diff3", "am", *args, env=env, check=False)
                if result.returncode and (unmerged := (await worktree.status()).unmerged):
                    if notes := await auto_resolve_prompts(worktree, unmerged):
                        state.prompt_notes.setdefault(sha, {}).update(notes)
                    if not (await worktree.status()).unmerged:
                        checkpoint(store, state, control)
                        continue
                    state.phase = "conflict"
                    if sha not in state.manual_conflicts:
                        state.manual_conflicts.append(sha)
                    checkpoint(store, state, control)
                    return state
                if result.returncode:
                    raise CommandError(result)
                head = await worktree.resolve("HEAD")
            state.replayed[sha] = head
            state.step_head = ""
            state.index += 1
            state.phase = "paused" if control.pause_after_commit and state.index < len(state.commits) else "ready"
            checkpoint(store, state, control)
            if state.phase == "paused":
                return state
        state.result_head = await worktree.resolve("HEAD")
        state.phase = "finishing"
        checkpoint(store, state, control)
        return await finish_transfer(repo, store, state, control)


async def finish_transfer(repo: Repository, store: StateStore, state: OperationState, control: RunControl) -> OperationState:
    if await repo.resolve(state.checkout_ref) != state.result_head:
        raise OperationError("The patch branch advanced before Gait could finish the transfer.")
    if state.temporary and state.worktree.exists():
        await operation_checkout(repo, state.worktree)
        await repo.git.run("worktree", "remove", "--", str(state.worktree))
    clear_patch_files(store, state)
    state.phase = "completed"
    checkpoint(store, state, control)
    return state


def checkpoint(store: StateStore, state: OperationState, control: RunControl) -> None:
    store.save_operation(state)
    if control.notify:
        control.notify(state.model_copy(deep=True))


def clear_patch_files(store: StateStore, state: OperationState) -> None:
    path = store.directory / "patches" / state.operation_id
    if path.is_dir():
        rmtree(path)


async def abort_transfer(repo: Repository) -> OperationState:
    store = StateStore(repo)
    with store.operation_lock():
        state = store.load_operation()
        if state is None or state.kind != "patch" or state.phase == "completed":
            raise OperationError("No active patch transfer can be aborted.")
        expected = list(state.replayed.values())[-1] if state.replayed else state.destination_head
        if state.worktree.exists() or not state.temporary:
            worktree = await operation_checkout(repo, state.worktree)
            if (worktree.git_dir / "rebase-apply" / "applying").exists():
                await worktree.git.run("am", "--abort")
            status = await worktree.status()
            if status.head not in {expected, state.destination_head} or status.branch != state.checkout_ref.removeprefix("refs/heads/"):
                raise OperationError("The patch checkout changed outside this operation.")
            if status.head != state.destination_head:
                await worktree.git.run("reset", "--keep", state.destination_head)
            if state.temporary:
                await repo.git.run("worktree", "remove", "--", str(worktree.root))
        if state.temporary and state.push_remote:
            ref = await repo.git.run("show-ref", "--verify", "--quiet", state.checkout_ref, check=False)
            if ref.returncode == 0:
                tip = await repo.resolve(state.checkout_ref)
                if tip != state.destination_head and (state.phase != "finishing" or tip != expected):
                    raise OperationError("The temporary patch branch changed outside this operation.")
                await repo.git.run("update-ref", "-d", state.checkout_ref, tip)
        elif state.temporary and state.phase == "finishing":
            tip = await repo.resolve(state.checkout_ref)
            if tip != state.destination_head:
                if await checkout_for(repo, state.checkout_ref):
                    raise OperationError("The patch branch is now checked out elsewhere.")
                await repo.git.run("update-ref", "-m", "gait: abort patch transfer", state.checkout_ref, state.destination_head, expected)
        clear_patch_files(store, state)
        store.clear_operation()
        return state


async def push_transfer(repo: Repository, state: OperationState) -> None:
    if not state.push_remote or not state.push_ref or state.phase != "completed":
        raise OperationError("This transfer has no completed remote target.")
    await repo.git.run("push", "--", state.push_remote, f"{state.result_head}:{state.push_ref}")
