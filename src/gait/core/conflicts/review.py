"""Read the original commit or combined merge changes separately from the index."""

from dataclasses import dataclass
from pathlib import Path

from gait.core.conflicts.session import ConflictSession
from gait.core.git.details import CommitDetails, FileChange, commit_details, commit_patch, parse_numstat
from gait.core.git.repo import Repository
from gait.core.transfer import transfer_source


@dataclass(frozen=True, slots=True)
class Review:
    repo: Repository
    tip: str
    files: tuple[FileChange, ...]
    details: CommitDetails | None = None
    base: str | None = None

    async def patch(self, path: Path | None = None) -> str:
        if self.base is None:
            return await commit_patch(self.repo, self.tip, path)
        paths = () if path is None else (path.as_posix(),)
        return await self.repo.git.text(
            "--literal-pathspecs", "diff", "--no-ext-diff", "--no-color", self.base, self.tip, "--", *paths
        )


async def review_conflict(session: ConflictSession) -> Review:
    repo, state = session.repo, session.state
    if state.kind == "merge":
        fork = (await repo.git.text("merge-base", state.destination_head, state.source_head)).strip()
        changed = await repo.git.text("diff", "--numstat", "--no-renames", "-z", fork, state.source_head, "--")
        return Review(repo, state.source_head, parse_numstat(changed), base=fork)
    sha = session.step
    source = await transfer_source(repo, state)
    commit = (await source.log(sha, 1))[0]
    details = await commit_details(source, commit)
    return Review(source, sha, details.files, details)
