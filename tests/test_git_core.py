"""Exercise Git's read layer on generated checkouts."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

from gait.core.git.inprogress import detect_operation
from gait.core.git.repo import AheadBehind, Repository
from gait.core.git.runner import CommandError
from tests.fixtures.demo_repo import DemoRepo


async def test_repository_and_worktrees(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    main, feature = await asyncio.gather(Repository.open(demo.main), Repository.open(demo.feature / "bot"))
    assert feature.root == demo.feature
    assert main.common_dir == feature.common_dir
    assert main.git_dir != feature.git_dir
    trees = await feature.worktrees()
    assert [(tree.path, tree.branch, tree.head) for tree in trees] == [
        (demo.main, "deploy4", demo.main_tip),
        (demo.feature, "feature/polls", demo.branch_tip),
    ]
    branches = {branch.name: branch for branch in await feature.branches()}
    assert branches["base/base"].remote
    assert branches["feature/polls"].ref == "refs/heads/feature/polls"
    assert await main.ahead_behind("feature/polls", "deploy4") == AheadBehind(4, 3)
    commits = await main.log("deploy4")
    assert commits[0].subject == "Fix /start for groups"
    assert commits[0].date == "2025-11-27"
    merge = next(commit for commit in commits if commit.sha == demo.fork)
    assert len(merge.parents) == 2
    assert commits[-1].parents == ()
    assert await main.log(limit=0) == []


async def test_status_preserves_rename_and_special_paths(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.feature)
    new_path = "renamed\nfile Python.py"
    await repo.git.run("mv", "--", "bot/polls.py", new_path)
    extra = repo.root / "odd file\n"
    extra.write_text("untracked\n")
    status = await repo.status()
    assert status.branch == "feature/polls"
    assert status.head == isolated_demo.branch_tip
    entries = {entry.path: entry for entry in status.entries}
    rename = entries[Path(new_path)]
    assert (rename.index, rename.worktree, rename.original) == ("R", ".", Path("bot/polls.py"))
    assert entries[Path(extra.name)].index == "?"
    assert status.dirty
    assert not status.unmerged


async def test_remote_urls_and_upstream_counts(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    await repo.git.run("remote", "add", "origin", str(isolated_demo.main))
    await repo.git.run("update-ref", "refs/remotes/origin/deploy4", isolated_demo.fork)
    await repo.git.run("branch", "--set-upstream-to=origin/deploy4", "deploy4")
    await repo.git.run("remote", "set-url", "--add", "--push", "origin", str(isolated_demo.feature))
    remote, = await repo.remotes()
    assert remote.fetch_url == str(isolated_demo.main)
    assert remote.push_urls == (str(isolated_demo.feature),)
    status = await repo.status()
    assert status.upstream == "origin/deploy4"
    assert status.counts == AheadBehind(3, 0)


async def test_runner_binary_output_and_command_error(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    payload = b"\x00\xff"
    sha = (await repo.git.run("hash-object", "-w", "--stdin", input_data=payload)).text.strip()
    assert (await repo.git.run("cat-file", "blob", sha)).stdout == payload
    with pytest.raises(CommandError) as error:
        await repo.git.run("rev-parse", "--verify", "refs/no-such-ref")
    assert error.value.result.argv[-1] == "refs/no-such-ref"
    assert "Needed a single revision" in error.value.result.error_text


async def test_detect_real_conflict(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.feature)
    assert await detect_operation(repo) is None
    result = await repo.git.run("merge", "--no-commit", "deploy4", check=False)
    assert result.returncode == 1
    operation = await detect_operation(repo)
    assert operation is not None
    assert operation.kind == "merge"
    assert set(operation.unmerged) == {Path("bot/polls.py"), Path("tests/test_polls.py"), Path("ai/prompt.md")}
    await repo.git.run("merge", "--abort")
    assert await detect_operation(repo) is None


@pytest.mark.parametrize("kind", ["rebase", "cherry-pick", "revert"])
async def test_adoptable_git_operations(isolated_demo: DemoRepo, kind: str) -> None:
    demo = isolated_demo
    repo = await Repository.open(demo.feature)
    if kind == "rebase":
        args = ("rebase", "deploy4")
    elif kind == "cherry-pick":
        args = ("cherry-pick", "deploy4~1")
    else:
        # Reverting the initial commit conflicts with files edited since it.
        root = (await repo.git.text("rev-list", "--max-parents=0", "HEAD")).strip()
        args = ("revert", "--no-edit", root)
    result = await repo.git.run(*args, check=False)
    assert result.returncode == 1
    operation = await detect_operation(repo)
    assert operation is not None
    assert operation.kind == kind
    assert Path("bot/polls.py") in operation.unmerged
    await repo.git.run(kind, "--abort")
    assert await detect_operation(repo) is None


async def test_commit_details_and_patch(isolated_demo: DemoRepo) -> None:
    from gait.core.git.details import commit_details, commit_patch

    repo = await Repository.open(isolated_demo.main)
    commit = (await repo.log("deploy4", 1))[0]
    details = await commit_details(repo, commit)
    assert commit.author == "Gait Fixture"
    assert datetime.fromisoformat(commit.authored_at) == datetime(2025, 11, 27, 12, tzinfo=UTC)
    assert [(change.path, change.added, change.removed) for change in details.files] == [(Path("bot/start.py"), 1, 0)]
    assert "+GROUPS = True" in await commit_patch(repo, commit.sha, Path("bot/start.py"))
    assert await commit_patch(repo, commit.sha, Path("bot/polls.py")) == ""
