"""Detect shared-base lineage in disposable commit graphs."""

import pytest

from gait.core.base_update import inspect_base
from gait.core.git.repo import Repository
from gait.core.operation import OperationError, prepare_operation
from gait.core.sequencer import Sequencer
from tests.fixtures.demo_repo import DemoRepo, commit, git


async def test_base_merge_history_prefers_another_merge(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    history = await inspect_base(repo)
    assert history.local.name == "deploy4"
    assert history.shared.name == "base/base"
    assert history.incoming == 1
    assert history.fork is None
    assert history.last_merge and history.last_merge.sha == isolated_demo.fork
    assert history.recommended == "merge"

    plan = await prepare_operation(repo, "merge", history.shared, history.local, fast_forward_destination=False)
    sequencer = Sequencer(repo)
    await sequencer.start(plan)
    result = await sequencer.advance()
    assert result.phase == "completed"
    (tip,) = await repo.log("deploy4", 1)
    assert tip.parents == (history.local.sha, history.shared.sha)
    assert await repo.resolve(history.shared.ref) == history.shared.sha


async def test_base_direct_fork_and_later_merge(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    original = await inspect_base(repo)
    assert original.last_merge
    shared_fork = original.last_merge.parents[1]
    git(repo.root, isolated_demo.env, "switch", "--create", "from-base", shared_fork)
    commit(repo.root, isolated_demo.env, "Customize shared base", {"project.txt": "project settings\n"})
    direct = await inspect_base(repo)
    assert direct.fork == shared_fork
    assert direct.last_merge is None
    assert direct.recommended == "rebase"

    git(repo.root, isolated_demo.env, "merge", "--no-ff", "-m", "Merge later base changes", original.shared.sha)
    combined = await inspect_base(repo)
    assert combined.fork == shared_fork
    assert combined.last_merge and combined.last_merge.sha == combined.local.sha
    assert combined.recommended == "merge"


async def test_base_requires_the_tracking_ref(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    await repo.git.run("update-ref", "-d", "refs/remotes/base/base")
    with pytest.raises(OperationError, match="No base/base tracking branch"):
        await inspect_base(repo)
