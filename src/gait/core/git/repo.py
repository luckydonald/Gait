"""Repository paths and Git's machine-readable listing formats."""

import asyncio
from dataclasses import dataclass
from itertools import batched
from pathlib import Path

from gait.core.git.runner import CommandError, Git


@dataclass(frozen=True, slots=True)
class AheadBehind:
    ahead: int = 0
    behind: int = 0


@dataclass(frozen=True, slots=True)
class Worktree:
    path: Path
    head: str | None
    ref: str | None
    bare: bool
    locked: str | None
    prunable: str | None

    @property
    def branch(self) -> str | None:
        return self.ref.removeprefix("refs/heads/") if self.ref else None


@dataclass(frozen=True, slots=True)
class Branch:
    ref: str
    sha: str
    upstream: str | None

    @property
    def name(self) -> str:
        return self.ref.removeprefix("refs/heads/").removeprefix("refs/remotes/")

    @property
    def remote(self) -> bool:
        return self.ref.startswith("refs/remotes/")


@dataclass(frozen=True, slots=True)
class Commit:
    sha: str
    short: str
    parents: tuple[str, ...]
    date: str
    subject: str
    author: str
    authored_at: str
    email: str


@dataclass(frozen=True, slots=True)
class StatusEntry:
    path: Path
    index: str
    worktree: str
    original: Path | None = None
    unmerged: bool = False


@dataclass(frozen=True, slots=True)
class Status:
    head: str | None
    branch: str | None
    upstream: str | None
    counts: AheadBehind | None
    entries: tuple[StatusEntry, ...]

    @property
    def dirty(self) -> bool:
        return bool(self.entries)

    @property
    def unmerged(self) -> tuple[Path, ...]:
        return tuple(entry.path for entry in self.entries if entry.unmerged)


@dataclass(frozen=True, slots=True)
class Remote:
    name: str
    fetch_url: str
    push_urls: tuple[str, ...]


def parse_worktrees(text: str) -> list[Worktree]:
    worktrees: list[Worktree] = []
    for record in text.split("\0\0"):
        attributes: dict[str, str] = {}
        for field in record.split("\0"):
            key, _, value = field.partition(" ")
            attributes[key] = value
        if "worktree" not in attributes:
            continue
        head = attributes.get("HEAD", "")
        worktrees.append(
            Worktree(
                Path(attributes["worktree"]), head if head.strip("0") else None, attributes.get("branch"),
                "bare" in attributes, attributes.get("locked"), attributes.get("prunable"),
            )
        )
    return worktrees


def parse_status(text: str) -> Status:
    fields = iter(text.rstrip("\0").split("\0"))
    headers: dict[str, str] = {}
    entries: list[StatusEntry] = []
    for field in fields:
        match field.partition(" ")[0]:
            case "#":
                name, _, value = field[2:].partition(" ")
                headers[name] = value
            case "1":
                _, xy, *_, name = field.split(" ", 8)
                entries.append(StatusEntry(Path(name), xy[0], xy[1]))
            case "2":
                _, xy, *_, name = field.split(" ", 9)
                entries.append(StatusEntry(Path(name), xy[0], xy[1], Path(next(fields))))
            case "u":
                _, xy, *_, name = field.split(" ", 10)
                entries.append(StatusEntry(Path(name), xy[0], xy[1], unmerged=True))
            case "?":
                entries.append(StatusEntry(Path(field[2:]), "?", "?"))
            case _:
                pass
    counts = None
    if "branch.ab" in headers:
        ahead, behind = map(int, headers["branch.ab"].split())
        counts = AheadBehind(ahead, -behind)
    head = headers.get("branch.oid")
    branch = headers.get("branch.head")
    return Status(
        None if head == "(initial)" else head,
        None if branch == "(detached)" else branch,
        headers.get("branch.upstream"),
        counts,
        tuple(entries),
    )


@dataclass(frozen=True, slots=True)
class Repository:
    root: Path
    git_dir: Path
    common_dir: Path

    @classmethod
    async def open(cls, path: Path) -> Repository:
        git = Git(path)
        root, git_dir, common_dir = await asyncio.gather(
            *(git.text("rev-parse", "--path-format=absolute", flag)
              for flag in ("--show-toplevel", "--git-dir", "--git-common-dir"))
        )
        return cls(*(Path(value.removesuffix("\n")) for value in (root, git_dir, common_dir)))

    @property
    def git(self) -> Git:
        return Git(self.root)

    async def worktrees(self) -> list[Worktree]:
        return parse_worktrees(await self.git.text("worktree", "list", "--porcelain", "-z"))

    async def branches(self) -> list[Branch]:
        output = await self.git.text(
            "for-each-ref", "--format=%(refname)%00%(objectname)%00%(upstream)%00%(symref)",
            "refs/heads/", "refs/remotes/",
        )
        branches: list[Branch] = []
        for record in output.splitlines():
            ref, sha, upstream, symbolic = record.split("\0")
            if not symbolic:
                branches.append(Branch(ref, sha, upstream or None))
        return branches

    async def status(self, *, all_untracked: bool = False) -> Status:
        untracked = ("--untracked-files=all",) if all_untracked else ()
        return parse_status(
            await self.git.text("--no-optional-locks", "status", "--porcelain=v2", "--branch", "-z", *untracked)
        )

    async def resolve(self, ref: str) -> str:
        return (await self.git.text("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")).strip()

    async def resolve_tree(self, ref: str) -> str:
        return (await self.git.text("rev-parse", "--verify", "--end-of-options", f"{ref}^{{tree}}")).strip()

    async def ahead_behind(self, branch: str, base: str) -> AheadBehind:
        branch_sha, base_sha = await asyncio.gather(self.resolve(branch), self.resolve(base))
        ahead, behind = map(
            int, (await self.git.text("rev-list", "--left-right", "--count", f"{branch_sha}...{base_sha}")).split()
        )
        return AheadBehind(ahead, behind)

    async def log(self, ref: str = "HEAD", limit: int = 30) -> list[Commit]:
        try:
            sha = await self.resolve(ref)
        except CommandError:
            if ref == "HEAD" and (await self.status()).head is None:
                return []
            raise
        return await self.read_log(f"-{limit}", sha)

    async def commits_reachable_from(self, commits: list[Commit], tip: str) -> set[str]:
        slots = asyncio.Semaphore(8)

        async def is_ancestor(commit: Commit) -> bool:
            async with slots:
                result = await self.git.run("merge-base", "--is-ancestor", commit.sha, tip, check=False)
            if result.returncode not in {0, 1}:
                raise CommandError(result)
            return result.returncode == 0

        matches = await asyncio.gather(*(is_ancestor(commit) for commit in commits))
        return {commit.sha for commit, match in zip(commits, matches, strict=True) if match}

    async def commits_between(self, base: str, tip: str, *, omit_merges: bool = False) -> list[Commit]:
        base_sha, tip_sha = await asyncio.gather(self.resolve(base), self.resolve(tip))
        args = ("--no-merges",) if omit_merges else ()
        return await self.read_log("--reverse", "--topo-order", *args, f"{base_sha}..{tip_sha}")

    async def read_log(self, *args: str) -> list[Commit]:
        output = await self.git.text(
            "log", "-z", "--format=%H%x00%h%x00%P%x00%as%x00%s%x00%an%x00%aI%x00%ae", *args, "--"
        )
        if not output:
            return []
        fields = output.removesuffix("\0").split("\0")
        return [
            Commit(full, short, tuple(parents.split()), date, subject, author, authored_at, email)
            for full, short, parents, date, subject, author, authored_at, email in batched(fields, 8, strict=True)
        ]

    async def remotes(self) -> list[Remote]:
        async def load(name: str) -> Remote:
            fetch, push = await asyncio.gather(
                self.git.text("remote", "get-url", "--", name),
                self.git.text("remote", "get-url", "--push", "--all", "--", name),
            )
            return Remote(name, fetch.rstrip("\n"), tuple(push.splitlines()))

        names = (await self.git.text("remote")).splitlines()
        return await asyncio.gather(*(load(name) for name in names))
