"""Verify remote ownership, tracking counts, and safe display URLs."""

import pytest

from gait.core.git.repo import Repository
from gait.core.remotes import Tracking, display_fetch_url, load_remote_branches
from tests.fixtures.demo_repo import DemoRepo, git
from tests.test_fetch_pull import local_upstream


@pytest.mark.parametrize(("url", "label"), [
    (
        "https://sample-user:fake-token@example.invalid:8443/team/repo.git?token=another#private",
        "https://example.invalid:8443/team/repo.git",
    ),
    ("ssh://private-user@[::1]/team/repo", "ssh://[::1]/team/repo"),
    ("git@example.invalid:team/repo", "example.invalid:team/repo"),
    ("../some@worktree:dir", "../some@worktree:dir"),
    ("https://sample-user:fake-token@[broken/repo", "(invalid URL)"),
])
def test_display_fetch_url_removes_credentials(url: str, label: str) -> None:
    assert display_fetch_url(url) == label


async def test_remotes_use_the_longest_name_and_keep_every_tracker(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    fixture = local_upstream(demo)
    git(demo.main, demo.env, "fetch", "--quiet", "--", "origin")
    git(demo.main, demo.env, "branch", "mirror", "HEAD~1")
    git(demo.main, demo.env, "branch", "--set-upstream-to=origin/deploy4", "mirror")
    # Git can read overlapping remote names from config even when remote add rejects them.
    git(demo.main, demo.env, "config", "remote.origin/team.url", str(fixture.remote))
    git(demo.main, demo.env, "update-ref", "refs/remotes/origin/team/main", fixture.incoming)
    git(demo.main, demo.env, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/deploy4")
    git(demo.main, demo.env, "remote", "add", "unfetched", "../unfetched")

    repo = await Repository.open(demo.main)
    remotes = {remote.name: remote for remote in await load_remote_branches(repo)}
    assert list(remotes) == ["origin", "origin/team", "unfetched"]
    assert [entry.branch.name for entry in remotes["origin"].branches] == ["origin/deploy4", "origin/feature/rss"]
    tracked, untracked = remotes["origin"].branches
    assert tracked.tracking == (
        Tracking("deploy4", incoming=3, outgoing=3),
        Tracking("mirror", incoming=3, outgoing=2),
    )
    assert not untracked.tracking
    assert [entry.branch.name for entry in remotes["origin/team"].branches] == ["origin/team/main"]
    assert not remotes["unfetched"].branches
