"""Fetch and pull using temporary repositories as remotes."""

from dataclasses import dataclass
from pathlib import Path

import pytest

from gait.core.fetch import fetch_all
from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.pull import PullStrategy, fast_forward_pull, prepare_pull, pull_operation
from gait.core.sequencer import Sequencer
from tests.fixtures.demo_repo import DemoRepo, commit, git


@dataclass(frozen=True, slots=True)
class RemoteFixture:
    demo: DemoRepo
    remote: Path
    tracked: str
    incoming: str


def local_upstream(demo: DemoRepo, *, diverged: bool = True, failed_remote: bool = False) -> RemoteFixture:
    env = demo.env
    remote = demo.main.parent / "remote-source"
    git(demo.main, env, "clone", "--quiet", "--single-branch", "--branch", "deploy4", "--", str(demo.main), str(remote))
    if diverged:
        git(remote, env, "reset", "--hard", demo.fork)
    tracked = git(remote, env, "rev-parse", "HEAD")
    git(demo.main, env, "remote", "add", "origin", str(remote))
    git(demo.main, env, "fetch", "--quiet", "--", "origin")
    git(demo.main, env, "branch", "--set-upstream-to=origin/deploy4")
    if failed_remote:
        git(demo.main, env, "remote", "add", "unavailable", "../missing-gait-remote")
    commit(remote, env, "Add feed parser", {"bot/rss.py": "FEED = True\n"})
    if diverged:
        commit(remote, env, "Change poll text upstream", {
            "bot/polls.py": "def prompt() -> str:\n    return 'Upstream poll'\n",
            "ai/prompt.md": "# Prompts\n\nInitial request.\n\nUpstream prompt.\n",
        })
    incoming = commit(remote, env, "Document feeds", {"rss.md": "# Feeds\n"})
    git(remote, env, "switch", "-c", "feature/rss", tracked)
    commit(remote, env, "Add feed tests", {"tests/test_rss.py": "def test_feed():\n    assert True\n"})
    return RemoteFixture(demo, remote, tracked, incoming)


async def test_fetch_tracks_branch_changes_and_remote_failures(isolated_demo: DemoRepo) -> None:
    fixture = local_upstream(isolated_demo, failed_remote=True)
    repo = await Repository.open(fixture.demo.main)
    origin, failed = await fetch_all(repo)
    assert origin.command.returncode == 0
    assert failed.command.returncode and "missing-gait-remote" in failed.command.error_text
    updated, added = origin.branches
    assert (updated.name, updated.before, updated.after) == ("deploy4", fixture.tracked, fixture.incoming)
    assert [commit.subject for commit in updated.commits] == ["Document feeds", "Change poll text upstream", "Add feed parser"]
    assert added.name == "feature/rss"
    assert added.before is None
    assert [commit.subject for commit in added.commits] == ["Add feed tests"]
    assert (await fetch_all(repo))[0].branches == ()


async def test_pull_fast_forward_keeps_a_backup(isolated_demo: DemoRepo) -> None:
    fixture = local_upstream(isolated_demo, diverged=False)
    repo = await Repository.open(fixture.demo.main)
    preview = await prepare_pull(repo, fetch=True)
    assert await repo.resolve("HEAD") == fixture.tracked
    assert preview.upstream.sha == fixture.incoming
    assert not preview.outgoing
    assert "fast-forwarded" in await fast_forward_pull(repo, preview)
    assert await repo.resolve("HEAD") == fixture.incoming
    assert await repo.resolve(f"bak/{fixture.tracked}") == fixture.tracked


async def test_pull_fast_forward_refuses_divergence_and_dirty_checkouts(isolated_demo: DemoRepo) -> None:
    fixture = local_upstream(isolated_demo)
    repo = await Repository.open(fixture.demo.main)
    preview = await prepare_pull(repo, fetch=True)
    with pytest.raises(OperationError, match=r"diverged \(3 local, 3 incoming\)"):
        await fast_forward_pull(repo, preview)
    assert await repo.resolve("HEAD") == fixture.demo.main_tip
    (fixture.demo.main / "dirty").write_text("keep me", encoding="utf-8")
    with pytest.raises(OperationError, match="uncommitted changes"):
        await prepare_pull(repo, fetch=False)


@pytest.mark.parametrize("strategy", ["rebase", "merge"])
async def test_diverged_pull_uses_conflict_sequencer(isolated_demo: DemoRepo, strategy: PullStrategy) -> None:
    fixture = local_upstream(isolated_demo)
    repo = await Repository.open(fixture.demo.main)
    preview = await prepare_pull(repo, fetch=True)
    plan = await pull_operation(repo, preview, strategy)
    sequencer = Sequencer(repo)
    await sequencer.start(plan)
    state = await sequencer.advance()
    assert state.phase == "conflict"
    assert await sequencer.conflicts(state) == (Path("bot/polls.py"),)
    assert "Main prompt." in (repo.root / "ai/prompt.md").read_text(encoding="utf-8")
    assert "Upstream prompt." in (repo.root / "ai/prompt.md").read_text(encoding="utf-8")
    await repo.git.run("checkout", "--theirs", "--", "bot/polls.py")
    await repo.git.run("add", "--", "bot/polls.py")
    completed = await sequencer.advance(resume=True)
    assert completed.phase == "completed"
    assert await repo.resolve("origin/deploy4") == fixture.incoming
    assert await repo.resolve("deploy4") == completed.result_head
