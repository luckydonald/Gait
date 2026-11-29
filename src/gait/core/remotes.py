"""Configured fetch remotes and their local tracking relationships."""

import asyncio
import re
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from gait.core.git.repo import Branch, Repository


@dataclass(frozen=True, slots=True)
class Tracking:
    local: str
    incoming: int
    outgoing: int


@dataclass(frozen=True, slots=True)
class RemoteBranch:
    branch: Branch
    tracking: tuple[Tracking, ...]


@dataclass(frozen=True, slots=True)
class RemoteBranches:
    name: str
    fetch_url: str
    branches: tuple[RemoteBranch, ...]


def display_fetch_url(url: str) -> str:
    if "://" not in url:
        scp = re.fullmatch(r"[^/@]+@([^/@]+:.+)", url)
        return scp[1] if scp else url
    try:
        parts = urlsplit(url)
    except ValueError:
        return "(invalid URL)"
    host = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


async def load_remote_branches(repo: Repository) -> list[RemoteBranches]:
    remotes, branches = await asyncio.gather(repo.remotes(), repo.branches())
    prefixes = sorted((f"refs/remotes/{remote.name}/" for remote in remotes), key=len, reverse=True)
    trackers: dict[str, list[Branch]] = defaultdict(list)
    grouped: dict[str, list[Branch]] = defaultdict(list)
    for branch in branches:
        if branch.remote:
            owner = next((prefix for prefix in prefixes if branch.ref.startswith(prefix)), None)
            if owner is not None:
                grouped[owner].append(branch)
        elif branch.upstream:
            trackers[branch.upstream].append(branch)

    slots = asyncio.Semaphore(8)

    async def count(branch: Branch, local: Branch) -> Tracking:
        async with slots:
            counts = await repo.ahead_behind(branch.sha, local.sha)
        return Tracking(local.name, incoming=counts.ahead, outgoing=counts.behind)

    async def remote_branch(branch: Branch) -> RemoteBranch:
        tracking = await asyncio.gather(*(count(branch, local) for local in trackers[branch.ref]))
        return RemoteBranch(branch, tuple(tracking))

    async def remote_branches(name: str, url: str) -> RemoteBranches:
        rows = await asyncio.gather(*(remote_branch(branch) for branch in grouped[f"refs/remotes/{name}/"]))
        return RemoteBranches(name, display_fetch_url(url), tuple(rows))

    return await asyncio.gather(*(remote_branches(remote.name, remote.fetch_url) for remote in remotes))
