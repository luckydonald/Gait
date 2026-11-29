"""Exercise the Gait replay engine in fresh Git worktrees."""

from pathlib import Path

import pytest

from gait.core.git.repo import Repository
from gait.core.operation import OperationError, OperationPlan, prepare_operation
from gait.core.replay_apply import MERGE_MESSAGE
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
    with pytest.raises(OperationError, match="changed since Gait started"):
        state = await seq.advance(resume=True)
        assert state.phase == "conflict"
        worktree = await Repository.open(state.worktree)
        for path in await seq.conflicts(state):
            (worktree.root / path).write_text("resolved = True\n")
            await worktree.git.run("add", "--", path.as_posix())
        await seq.advance()

    await seq.abort()

    assert await repo.resolve("deploy4") == other_head
    assert await repo.resolve("feature/polls") == demo.branch_tip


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

    async def interrupt_after_commit(checkout: Repository, state: OperationState, sha: str) -> str:
        await commit_step(checkout, state, sha)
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
