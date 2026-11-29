"""Verify backup tags for other refs in isolated repositories."""

import asyncio

import pytest

from gait.core.backup import create_backup_tag
from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError
from tests.fixtures.demo_repo import DemoRepo


async def test_fallback_backs_up_named_commit_without_pruning(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    await repo.git.run("tag", "bak/keep", isolated_demo.fork)
    tags = await asyncio.gather(
        create_backup_tag(repo, "feature/polls"),
        create_backup_tag(repo, "feature/polls"),
    )
    expected = f"bak/{isolated_demo.branch_tip}"
    assert tags == [expected, expected]
    assert await repo.resolve(f"refs/tags/{expected}") == isolated_demo.branch_tip
    assert await repo.resolve("bak/keep") == isolated_demo.fork
    assert await repo.resolve("HEAD") == isolated_demo.main_tip


async def test_fallback_preserves_conflicting_existing_tag(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    tag = f"bak/{isolated_demo.branch_tip}"
    await repo.git.run("tag", tag, isolated_demo.fork)
    with pytest.raises(CommandError):
        await create_backup_tag(repo, "feature/polls")
    assert await repo.resolve(tag) == isolated_demo.fork


async def test_checkout_helper_receives_pinned_sha_and_worktree(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.feature)
    scripts = repo.root / "scripts"
    scripts.mkdir()
    (scripts / "tag_backup.py").write_text(
        "from subprocess import run\n"
        "def create_backup_tag(ref, cwd):\n"
        "    tag = f'bak/{ref}'\n"
        "    run(['git', 'tag', '--no-sign', tag, ref], cwd=cwd, check=True)\n"
        "    run(['git', 'tag', '--no-sign', 'called-from-worktree', ref], cwd=cwd, check=True)\n"
        "    return tag\n",
        encoding="utf-8",
    )

    tag = await create_backup_tag(repo, "deploy4")

    assert tag == f"bak/{isolated_demo.main_tip}"
    assert await repo.resolve("called-from-worktree") == isolated_demo.main_tip
    assert not (scripts / "__pycache__").exists()


async def test_legacy_checkout_script_uses_fallback(isolated_demo: DemoRepo) -> None:
    repo = await Repository.open(isolated_demo.main)
    scripts = repo.root / "scripts"
    scripts.mkdir()
    (scripts / "tag_backup.py").write_text(
        "if __name__ == '__main__':\n    raise SystemExit('Gait should load this module, never run its CLI')\n",
        encoding="utf-8",
    )
    assert await create_backup_tag(repo) == f"bak/{isolated_demo.main_tip}"
