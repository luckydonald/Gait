"""Fetch summaries from snapshots of the remote-tracking refs."""

from dataclasses import dataclass

from gait.core.git.repo import Branch, Commit, Repository
from gait.core.git.runner import CommandResult


@dataclass(frozen=True, slots=True)
class FetchedBranch:
    ref: str
    name: str
    before: str | None
    after: str | None
    commits: tuple[Commit, ...]


@dataclass(frozen=True, slots=True)
class FetchReport:
    remote: str
    command: CommandResult
    branches: tuple[FetchedBranch, ...]


async def tracking_branches(repo: Repository, remote: str) -> dict[str, Branch]:
    prefix = f"refs/remotes/{remote}/"
    return {branch.ref: branch for branch in await repo.branches() if branch.ref.startswith(prefix)}


async def fetch_remote(repo: Repository, remote: str) -> FetchReport:
    before = await tracking_branches(repo, remote)
    command = await repo.git.run("fetch", "--", remote, env={"GIT_TERMINAL_PROMPT": "0"}, check=False)
    after = await tracking_branches(repo, remote)
    changes: list[FetchedBranch] = []
    for ref in sorted(before.keys() | after.keys()):
        old = before[ref].sha if ref in before else None
        new = after[ref].sha if ref in after else None
        if old == new:
            continue
        commits: list[Commit] = []
        if new and old:
            commits = await repo.commits_between(old, new)
        elif new:
            exclusions = tuple(f"^{sha}" for sha in sorted({branch.sha for branch in before.values()}))
            commits = await repo.read_log("--reverse", "--topo-order", new, *exclusions)
        changes.append(FetchedBranch(ref, ref.removeprefix(f"refs/remotes/{remote}/"), old, new, tuple(reversed(commits))))
    return FetchReport(remote, command, tuple(changes))


async def fetch_all(repo: Repository) -> list[FetchReport]:
    reports: list[FetchReport] = []
    names = (await repo.git.text("remote")).splitlines()
    for name in names:
        skip = await repo.git.run("config", "--bool", "--get", f"remote.{name}.skipFetchAll", check=False)
        if skip.text.strip() == "true":
            continue
        reports.append(await fetch_remote(repo, name))
    return reports
