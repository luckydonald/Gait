"""Exercise the Gait replay engine in fresh Git worktrees."""

from pathlib import Path

import pytest

from gait.core.git.repo import Repository
from gait.core.operation import OperationError, OperationPlan, prepare_operation
from gait.core.replay_apply import MERGE_MESSAGE
from gait.core.replay_worktrees import DestinationMoved
from gait.core.sequencer import RunControl, Sequencer
from gait.core.state import CommitEdit, OperationKind, OperationState
from gait.core import replay_apply
from gait.core.continuation import prepare_handoff
from tests.fixtures.demo_repo import DemoRepo, commit

SUBPROJECT_LOG = "sync_todo/ai/prompt.md"


async def plan_for(repo: Repository, kind: OperationKind, source: str = "feature/polls") -> OperationPlan:
    branches = {branch.name: branch for branch in await repo.branches()}
    return await prepare_operation(repo, kind, branches[source], branches["deploy4"])


async def test_clean_rebase_in_temporary_checkout(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    main = await Repository.open(demo.main)
    await main.git.run("branch", "feature/clean", demo.fork)
    await main.git.run("update-ref", "refs/heads/feature/clean", "feature/polls~3")
    seq = Sequencer(main)
    plan = await plan_for(main, "rebase", "feature/clean")
    state = await seq.start(plan, {plan.commits[0].sha: CommitEdit(message="Rewrite the message", author_name="Edited")})
    assert state.temporary
    assert await main.resolve(state.backup) == plan.source.sha

    state = await seq.advance()

    assert state.phase == "completed"
    assert not state.worktree.exists()
    assert await main.resolve("feature/clean") == await main.resolve("deploy4") == state.result_head
    commit = (await main.log(limit=1))[0]
    assert commit.parents == (demo.main_tip,)
    assert commit.subject == "Rewrite the message"
    assert commit.author == "Edited"
    assert (main.root / "bot/poll_types.py").is_file()
    assert not (await main.status()).dirty


async def test_rebase_pause_conflict_continue_and_prompt_auto_merge(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    main = await Repository.open(demo.main)
    await Sequencer(main).start(await plan_for(main, "rebase"))
    seen: list[OperationState] = []
    paused = await Sequencer(main).advance(RunControl(True, seen.append))
    assert paused.phase == "paused" and paused.index == 1
    assert any(state.phase == "applying" for state in seen)
    assert await main.resolve("feature/polls") == demo.branch_tip
    assert await main.resolve("deploy4") == demo.main_tip
    assert (await Sequencer(main).advance()).index == 1

    conflicted = await Sequencer(main).advance(resume=True)
    assert conflicted.phase == "conflict" and conflicted.index == 2
    assert set(await Sequencer(main).conflicts(conflicted)) == {Path("bot/polls.py"), Path("tests/test_polls.py")}
    assert sum(note.get("ai/prompt.md", 0) for note in conflicted.prompt_notes.values()) == 2
    prompt = (demo.feature / "ai/prompt.md").read_text()
    assert prompt.index("Main prompt.") < prompt.index("Branch prompt.")
    assert (await Sequencer(main).advance()).phase == "conflict"

    checkout = await Repository.open(conflicted.worktree)
    (checkout.root / "bot/polls.py").write_text("def prompt() -> str:\n    return 'resolved'\n")
    (checkout.root / "tests/test_polls.py").write_text("from bot.polls import prompt\nassert prompt() == 'resolved'\n")
    await checkout.git.run("add", "--", "bot/polls.py", "tests/test_polls.py")
    final = await Sequencer(main).advance()
    assert final.phase == "completed"
    assert await main.resolve("deploy4") == final.result_head
    assert (await checkout.status()).branch == "feature/polls"
    assert (checkout.root / "bot/polls.py").read_text().endswith("return 'resolved'\n")
    assert len(final.manual_conflicts) == 1


async def test_abort_restores_linked_worktree_and_refs(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.feature)
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase"))
    state = await seq.advance()
    assert state.phase == "conflict"

    await seq.abort()

    assert seq.store.load_operation() is None
    assert await repo.resolve("deploy4") == demo.main_tip
    assert await repo.resolve("feature/polls") == demo.branch_tip
    assert (await repo.status()).branch == "feature/polls"
    assert not (await repo.status()).dirty
    assert await repo.resolve(state.backup) == demo.branch_tip


async def test_abort_restores_destination_autostash(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    tracked = repo.root / "bot/start.py"
    tracked.write_text("STAGED = True\n", encoding="utf-8")
    await repo.git.run("add", "--", "bot/start.py")
    tracked.write_text("UNSTAGED = True\n", encoding="utf-8")
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase"), autostash=repo.root)
    state = await seq.advance()

    assert state.phase == "conflict"
    assert state.autostash and state.autostash.sha
    assert not (await repo.status()).dirty
    (repo.root / "newer.txt").write_text("Save separately\n", encoding="utf-8")
    await repo.git.run("stash", "push", "--include-untracked", "-m", "Newer stash")
    newer_stash = await repo.resolve("refs/stash")
    result = await Sequencer(repo).abort()

    assert result.autostash and not result.autostash.warning
    assert await repo.resolve("deploy4") == isolated_demo.main_tip
    assert await repo.git.text("show", ":bot/start.py") == "STAGED = True\n"
    assert tracked.read_text(encoding="utf-8") == "UNSTAGED = True\n"
    assert (await repo.git.text("stash", "list", "--format=%H")).splitlines() == [newer_stash]


async def test_conflicting_autostash_is_kept_after_fast_forward(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    await repo.git.run("switch", "-c", "feature/startup", "deploy4")
    tracked = repo.root / "bot/start.py"
    tracked.write_text("FROM_BRANCH = True\n", encoding="utf-8")
    await repo.git.run("add", "--", "bot/start.py")
    await repo.git.run("commit", "-m", "Change startup")
    await repo.git.run("switch", "deploy4")
    tracked.write_text("FROM_CHECKOUT = True\n", encoding="utf-8")
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase", "feature/startup"), autostash=repo.root)
    final = await seq.advance()

    assert final.phase == "completed" and final.destination_moved
    assert await repo.resolve("deploy4") == await repo.resolve("feature/startup")
    assert final.autostash and final.autostash.warning
    assert await repo.resolve("refs/stash") == final.autostash.sha
    assert await repo.git.text("show", "refs/stash:bot/start.py") == "FROM_CHECKOUT = True\n"
    assert (await repo.status()).unmerged == (Path("bot/start.py"),)


async def test_merge_commit_keeps_both_parents_and_preedited_message(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "merge"), {MERGE_MESSAGE: CommitEdit(message="Merge polls after review")})
    assert (await seq.advance()).phase == "conflict"
    assert await repo.resolve("deploy4") == demo.main_tip
    for name in ("bot/polls.py", "tests/test_polls.py"):
        (repo.root / name).write_text("resolved = True\n")
    await repo.git.run("add", "--", "bot/polls.py", "tests/test_polls.py")

    final = await seq.advance()

    assert final.phase == "completed"
    commit = (await repo.log("deploy4", 1))[0]
    assert commit.parents == (demo.main_tip, demo.branch_tip)
    assert commit.subject == "Merge polls after review"
    assert (await repo.status()).branch == "deploy4"
    assert "Branch prompt." in (repo.root / "ai/prompt.md").read_text()


async def test_failed_fast_forward_does_not_overwrite_other_changes(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    branch = await plan_for(repo, "rebase")
    await seq.start(branch)
    await seq.advance(RunControl(True))
    await repo.git.run("commit", "--allow-empty", "-m", "Outside Gait")
    other_head = await repo.resolve("HEAD")
    with pytest.raises(DestinationMoved, match="changed since Gait started") as caught:
        state = await seq.advance(resume=True)
        assert state.phase == "conflict"
        worktree = await Repository.open(state.worktree)
        for path in await seq.conflicts(state):
            (worktree.root / path).write_text("resolved = True\n")
            await worktree.git.run("add", "--", path.as_posix())
        await seq.advance()

    assert caught.value.old_tip == demo.main_tip
    assert caught.value.new_tip == other_head and caught.value.count == 1
    assert await repo.resolve("feature/polls") == demo.branch_tip
    await seq.abort()

    assert await repo.resolve("deploy4") == other_head
    assert await repo.resolve("feature/polls") == demo.branch_tip


async def stage_poll_resolution(seq: Sequencer, state: OperationState) -> None:
    checkout = await Repository.open(state.worktree)
    for path in await seq.conflicts(state):
        (checkout.root / path).write_text("RESOLVED = True\n")
        await checkout.git.run("add", "--", path.as_posix())


@pytest.mark.parametrize("checkpoint", ["normal", "old-code", "already-switched"])
async def test_restack_keeps_resolutions_and_edited_author(isolated_demo: DemoRepo, checkpoint: str) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    plan = await plan_for(repo, "rebase")
    edited = plan.commits[2].sha
    await seq.start(plan, {edited: CommitEdit(message="Resolved polls", author_name="Replay Editor")})
    conflict = await seq.advance()
    first_move = commit(demo.main, demo.env, "Update main prompt", {
        "ai/prompt.md": (demo.main / "ai/prompt.md").read_text() + "\nLater main prompt.\n",
    })
    new_tip = commit(demo.main, demo.env, "Destination work", {"destination.txt": "Keep this\n"})
    await stage_poll_resolution(seq, conflict)
    with pytest.raises(DestinationMoved) as caught:
        await seq.advance()
    assert caught.value.new_tip == new_tip and caught.value.count == 2
    finished = seq.active_state()
    if checkpoint == "old-code":
        await repo.git.run("update-ref", finished.checkout_ref, finished.result_head, finished.source_head)
    elif checkpoint == "already-switched":
        checkout = await Repository.open(finished.worktree)
        await checkout.git.run("switch", "--detach", new_tip)

    ready = await seq.restack()
    assert ready.phase == "ready" and ready.index == 0 and not ready.replayed and not ready.result_head
    assert ready.commits == [finished.replayed[sha] for sha in finished.commits]
    assert ready.edits == {finished.replayed[edited]: finished.edits[edited]}
    assert ready.prompt_notes == finished.prompt_notes and ready.manual_conflicts == finished.manual_conflicts
    assert ready.backup == finished.backup and ready.source_head == demo.branch_tip
    assert await repo.resolve(f"bak/{finished.result_head}") == finished.result_head
    assert await repo.resolve("feature/polls") == demo.branch_tip

    final = await seq.advance()
    assert final.phase == "completed" and final.destination_moved
    assert final.destination_head == new_tip
    assert await repo.resolve("deploy4") == await repo.resolve("feature/polls") == final.result_head
    assert await repo.resolve("deploy4~4") == new_tip and await repo.resolve("deploy4~5") == first_move
    resolved = (await repo.log("deploy4~1", 1))[0]
    assert resolved.subject == "Resolved polls" and resolved.author == "Replay Editor"
    assert (demo.main / "bot/polls.py").read_text() == "RESOLVED = True\n"
    assert (demo.main / "ai/prompt.md").read_text().endswith("Later main prompt.\n\nBranch prompt.\n")
    assert final.prompt_notes[finished.replayed[edited]] == {"ai/prompt.md": 2}


async def test_restack_can_conflict_and_abort_to_the_original_branch(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase"))
    conflict = await seq.advance()
    new_tip = commit(demo.main, demo.env, "Revise wording again", {"bot/polls.py": "DESTINATION = True\n"})
    await stage_poll_resolution(seq, conflict)
    with pytest.raises(DestinationMoved):
        await seq.advance()
    old_result = seq.active_state().result_head
    await seq.restack()

    stopped = await seq.advance()
    assert stopped.phase == "conflict"
    assert await seq.conflicts(stopped) == (Path("bot/polls.py"),)
    assert len(stopped.manual_conflicts) == 2
    await seq.abort()

    assert await repo.resolve("feature/polls") == demo.branch_tip
    assert await repo.resolve("deploy4") == new_tip
    assert await repo.resolve(f"bak/{old_result}") == old_result
    checkout = await Repository.open(demo.feature)
    assert (await checkout.status()).branch == "feature/polls"
    assert not (await checkout.status()).dirty and seq.store.load_operation() is None


async def test_finish_preserves_destination_that_already_contains_result(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase"))
    conflict = await seq.advance()
    await stage_poll_resolution(seq, conflict)
    await seq.advance(RunControl(True))
    paused = await seq.advance(RunControl(True), resume=True)
    checkout = await Repository.open(paused.worktree)
    replay_tip = await checkout.resolve("HEAD")
    await repo.git.run("merge", "--ff-only", replay_tip)
    new_tip = commit(demo.main, demo.env, "Follow-up", {"destination.txt": "Keep this\n"})

    complete = await seq.advance(resume=True)
    assert complete.phase == "completed" and not complete.destination_moved
    assert await repo.resolve("deploy4") == new_tip
    assert await repo.resolve("feature/polls") == complete.result_head == replay_tip


async def test_finish_and_restack_refuse_rewritten_destination(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    await seq.start(await plan_for(repo, "rebase"))
    conflict = await seq.advance()
    await repo.git.run("reset", "--keep", demo.fork)
    rewritten = commit(demo.main, demo.env, "Different destination history", {"destination.txt": "Keep this\n"})
    await stage_poll_resolution(seq, conflict)

    for action in (seq.advance, seq.restack):
        with pytest.raises(OperationError, match="changed since Gait started.*rewritten.*gait abort") as caught:
            await action()
        assert not isinstance(caught.value, DestinationMoved)
    assert await repo.resolve("feature/polls") == demo.branch_tip
    await seq.abort()
    assert await repo.resolve("deploy4") == rewritten


async def test_rejects_dirty_worktree_and_stale_preview(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    plan = await plan_for(repo, "rebase")
    dirty = demo.feature / "untracked"
    dirty.write_text("work in progress")
    with pytest.raises(OperationError, match="uncommitted changes"):
        await seq.start(plan)
    dirty.unlink()
    await repo.git.run("commit", "--allow-empty", "-m", "Moved after preview")
    with pytest.raises(OperationError, match="since preview"):
        await seq.start(plan)
    assert seq.store.load_operation() is None


async def test_resume_after_git_commit_before_checkpoint(
    isolated_demo: DemoRepo, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from gait.core.replay_apply import commit_step

    demo = isolated_demo
    repo = await Repository.open(demo.main)
    seq = Sequencer(repo)
    await repo.git.run("branch", "feature/clean", "feature/polls~3")
    plan = await plan_for(repo, "rebase", "feature/clean")
    await seq.start(plan)

    async def interrupt_after_commit(checkout: Repository, state: OperationState, sha: str, message: str) -> str:
        await commit_step(checkout, state, sha, message)
        raise asyncio.CancelledError

    with monkeypatch.context() as patch:
        patch.setattr("gait.core.sequencer.commit_step", interrupt_after_commit)
        with pytest.raises(asyncio.CancelledError):
            await seq.advance()
    stopped = seq.active_state()
    assert stopped.phase == "committing"
    checkout = await Repository.open(stopped.worktree)
    saved_commit = await checkout.resolve("HEAD")
    assert saved_commit != stopped.step_head

    final = await Sequencer(repo).advance()

    assert final.phase == "completed"
    assert final.result_head == saved_commit
    assert await repo.resolve("deploy4") == saved_commit


async def subproject_prompt_branches(demo: DemoRepo) -> Repository:
    """Branch `feature/sub` and `deploy4` both append to a prompt log that lives inside a subproject."""
    main = await Repository.open(demo.main)
    commit(demo.main, demo.env, "Add the subproject log", {SUBPROJECT_LOG: "# Prompts\n\nInitial request.\n"})
    await main.git.run("branch", "feature/sub")
    commit(demo.main, demo.env, "ai: updated prompt", {SUBPROJECT_LOG: "# Prompts\n\nInitial request.\n\nMain prompt.\n"})
    await main.git.run("switch", "feature/sub")
    commit(demo.main, demo.env, "ai: Plan: Branch work.", {
        SUBPROJECT_LOG: "# Prompts\n\nInitial request.\n\nBranch prompt.\n",
        "sync_todo/ai/plans/001_branch.md": "# Branch\n",
    })
    await main.git.run("switch", "deploy4")
    return main


async def test_rebase_auto_merges_subproject_prompt_log(isolated_demo: DemoRepo) -> None:
    main = await subproject_prompt_branches(isolated_demo)
    await Sequencer(main).start(await plan_for(main, "rebase", "feature/sub"))

    state = await Sequencer(main).advance()

    assert state.phase == "completed"
    assert (main.root / SUBPROJECT_LOG).read_text() == "# Prompts\n\nInitial request.\n\nMain prompt.\n\nBranch prompt.\n"
    assert list(state.prompt_notes.values()) == [{SUBPROJECT_LOG: 2}]


@pytest.mark.parametrize("edited", [False, True])
async def test_resume_retries_untouched_prompt_log_conflict(
    isolated_demo: DemoRepo, monkeypatch: pytest.MonkeyPatch, edited: bool,
) -> None:
    main = await subproject_prompt_branches(isolated_demo)
    await Sequencer(main).start(await plan_for(main, "rebase", "feature/sub"))

    async def skip(repo: Repository, paths: tuple[Path, ...]) -> dict[str, int]:
        return {}

    with monkeypatch.context() as older_gait:
        older_gait.setattr(replay_apply, "auto_resolve_prompts", skip)
        state = await Sequencer(main).advance()
    assert state.phase == "conflict"
    checkout = await Repository.open(state.worktree)
    assert (await checkout.status()).unmerged == (Path(SUBPROJECT_LOG),)
    await prepare_handoff(main)
    log = checkout.root / SUBPROJECT_LOG
    if edited:
        log.write_text(log.read_text() + "manual edit\n")

    state = await Sequencer(main).advance(resume=True)

    if edited:
        assert state.phase == "conflict"
        assert log.read_text().endswith("manual edit\n")
        return
    assert state.phase == "completed"
    assert list(state.prompt_notes.values()) == [{SUBPROJECT_LOG: 2}]
    assert (main.root / SUBPROJECT_LOG).read_text().endswith("Main prompt.\n\nBranch prompt.\n")
