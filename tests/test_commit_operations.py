"""Commit editing and transfers through disposable Git repositories."""

from pathlib import Path

import pytest

from gait.core.continuation import continue_operation, prepare_handoff
from gait.core.editing.rename_file import parse_rename, render_rename
from gait.core.git.repo import Repository
from gait.core.operation import OperationError, OperationPlan
from gait.core.rewrite import initial_messages, pushed_commits, rename_commits
from gait.core.sequencer import Sequencer
from gait.core.state import StateStore
from gait.core.transfer import advance_transfer, start_transfer
from tests.fixtures.demo_repo import DemoRepo, commit, git


def test_rename_file_keeps_marker_like_message_lines() -> None:
    sha = "a" * 40
    messages = {sha: "Subject\n\n== abcdef0 ==\n\\== abcdef1 ==\n\n", "b" * 40: ""}
    assert parse_rename(render_rename("feature/polls", messages), set(messages)) == messages
    with pytest.raises(OperationError, match="Keep one SHA marker"):
        parse_rename(render_rename("feature/polls", {sha: "message"}), set(messages))


async def test_rename_keeps_graph_tree_and_backup(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    main = next(branch for branch in await repo.branches() if branch.name == "deploy4")
    history = await repo.read_log("--first-parent", main.sha)
    merge = next(commit for commit in history if len(commit.parents) == 2)
    base = merge.parents[1]
    assert await pushed_commits(repo, (base,)) == {base: ("base/base",)}
    edits = await initial_messages(repo, (merge.sha, base))
    edits[base] = "Retitle the shared base\n\nLonger body.\n"
    edits[merge.sha] = "Integrate the shared base\n"
    tip, backup = await rename_commits(repo, main, edits)
    assert await repo.resolve(backup) == main.sha
    assert await repo.resolve_tree(tip) == await repo.resolve_tree(main.sha)
    updated = await repo.read_log("--first-parent", tip)
    new_merge = next(commit for commit in updated if len(commit.parents) == 2)
    assert new_merge.subject == edits[merge.sha].strip()
    assert new_merge.parents[0] == merge.parents[0]
    (new_base,) = await repo.log(new_merge.parents[1], 1)
    assert new_base.author == merge.author
    assert new_base.subject == "Retitle the shared base"
    assert (await repo.status()).dirty is False


async def test_cherry_pick_replays_the_selected_order(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    branches = {branch.name: branch for branch in await repo.branches()}
    main, source = branches["deploy4"], branches["feature/polls"]
    commits = await repo.commits_between(isolated_demo.fork, source.sha)
    sequencer = Sequencer(repo)
    await sequencer.start(OperationPlan("cherry-pick", source, main, (commits[3], commits[0]), "direct"))
    result = await sequencer.advance()
    assert result.phase == "completed"
    assert result.result_head == await repo.resolve(main.ref)
    assert [item.subject for item in await repo.log(main.ref, 2)] == [commits[0].subject, commits[3].subject]
    assert await repo.resolve(source.ref) == source.sha
    assert await repo.resolve(result.backup) == main.sha


async def test_remote_patch_prepares_local_branch_for_approval(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    await repo.git.run("remote", "add", "base", str(isolated_demo.main))
    target = next(branch for branch in await repo.branches() if branch.name == "base/base")
    picked = (await repo.commits_between(isolated_demo.fork, isolated_demo.branch_tip))[0]
    state = await start_transfer(repo, repo, "feature/polls", target, (picked,), "direct", ask_to_push=True)
    assert state.ask_to_push
    assert not state.worktree.exists()
    result = await advance_transfer(repo)
    assert result.phase == "completed"
    assert not result.worktree.exists()
    assert await repo.resolve(result.checkout_ref) == result.result_head
    assert await repo.resolve(target.ref) == target.sha


@pytest.mark.parametrize("conflicts", [False, True])
async def test_patch_transfer_into_independent_repo(isolated_demo: DemoRepo, tmp_path: Path, conflicts: bool) -> None:
    source = await Repository.open(isolated_demo.main)
    commits = await source.commits_between(isolated_demo.fork, isolated_demo.branch_tip)
    target_path = tmp_path / "destination"
    target_path.mkdir()
    env = isolated_demo.env
    git(target_path, env, "init", "--initial-branch=destination")
    baseline = commit(target_path, env, "Independent repository", {
        "bot/polls.py": "def prompt() -> str:\n    return 'Local wording'\n",
        "ai/prompt.md": "# Prompts\n\nIndependent request.\n",
    })
    target = await Repository.open(target_path)
    (branch,) = await target.branches()
    picked = (commits[0], commits[2] if conflicts else commits[3])
    state = await start_transfer(source, target, "feature/polls", branch, picked, "direct", ask_to_push=True)
    assert not state.ask_to_push
    assert await target.resolve(state.backup) == baseline
    state = await advance_transfer(target)
    if conflicts:
        assert state.phase == "conflict"
        assert set((await target.status()).unmerged) == {Path("bot/polls.py"), Path("tests/test_polls.py")}
        assert (target_path / "ai/prompt.md").read_text() == "# Prompts\n\nIndependent request.\n\nBranch prompt.\n"
        assert state.prompt_notes == {picked[1].sha: {"ai/prompt.md": 2}}
        await prepare_handoff(target)
        await target.git.run("checkout", "--theirs", "--", "bot/polls.py", "tests/test_polls.py")
        await target.git.run("add", "--", "bot/polls.py", "tests/test_polls.py")
        state = (await continue_operation(target)).after
    assert state.phase == "completed"
    assert not any(path.exists() for path in state.patch_paths)
    assert StateStore(target).load_operation() == state
    result = await target.log("HEAD", 2)
    assert [item.subject for item in reversed(result)] == [item.subject for item in picked]
    assert result[0].authored_at == picked[1].authored_at
    assert result[0].author == picked[1].author
    assert await source.resolve("feature/polls") == isolated_demo.branch_tip
