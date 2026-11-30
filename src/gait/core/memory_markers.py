"""Add the markers which the memory deletion hook of luckydonald/base requires in commit messages.

The checkout's own hook script decides which deletions need a marker and where it goes.
Gait imports it from there, and a script which is missing, outdated or broken only produces a warning.
"""

import contextlib
import inspect
import io
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from gait.core.base_scripts import api_function, load_script, uses_base
from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.state import OperationState

MARKER_SCRIPT = Path("scripts/°base/git/hooks/commit/require_memory_delete_marker.py")
API_VERSION = 1
WARNING = "Gait could not add the memory deletion markers"


class MissingMarker(BaseModel):
    model_config = ConfigDict(frozen=True)

    marker: str
    paths: tuple[str, ...] = Field(min_length=1)


class MessageCheck(BaseModel):
    model_config = ConfigDict(frozen=True)

    missing: tuple[MissingMarker, ...]
    message: str

    @property
    def markers(self) -> tuple[str, ...]:
        return tuple(item.marker for item in self.missing)

    @property
    def digest(self) -> str:
        """Identifies the deletions which still need a marker, whatever the rest of the message says."""
        data = self.model_dump_json(include={"missing"})
        return sha256(data.encode("utf-8", errors="surrogatepass")).hexdigest()


@dataclass(frozen=True, slots=True)
class MemoryCheck:
    result: MessageCheck
    warning: str = ""


class MemoryReview(OperationError):
    """The commit deletes memory files which the original change kept, so the user has to confirm it."""

    def __init__(self, markers: tuple[MissingMarker, ...], diff: str) -> None:
        paths = "\n".join(f"  {path}" for item in markers for path in item.paths)
        super().__init__(f"This commit deletes memory files which the original change kept. Confirm before committing.\n{paths}")
        self.markers = markers
        self.diff = diff


def call_script(root: Path, message: str) -> MessageCheck | None:
    """Ask the checkout's hook script. Returns None if it is too old to offer an API."""
    with contextlib.redirect_stdout(io.StringIO()), load_script(root / MARKER_SCRIPT) as script:
        if not hasattr(script, "API_VERSION"):
            return None
        function = api_function(script, API_VERSION, "check_message")
        inspect.signature(function).bind(root, message)
        result: object = function(root, message)
    return MessageCheck.model_validate(result)


async def check_message(repo: Repository, message: str) -> MemoryCheck:
    """The markers `message` lacks for the staged deletions. Other repositories get it back unchanged."""
    unchanged = MessageCheck(missing=(), message=message)
    try:
        if not (repo.root / MARKER_SCRIPT).is_file() or not await uses_base(repo):
            return MemoryCheck(unchanged)
        result = call_script(repo.root, message)
        if result is None:
            deletions = await repo.git.run("diff", "--cached", "--quiet", "--diff-filter=D", "--", check=False)
            warning = f"{WARNING}: this checkout's script is too old. Update base/base." if deletions.returncode else ""
            return MemoryCheck(unchanged, warning)
        return MemoryCheck(result if result.missing else unchanged)
    except (Exception, SystemExit) as error:
        return MemoryCheck(unchanged, f"{WARNING}: {type(error).__name__}: {error}")


async def deleted_paths(repo: Repository, revisions: tuple[str, ...]) -> set[str]:
    output = await repo.git.text("diff", "--no-renames", "--diff-filter=D", "--name-only", "-z", *revisions, "--")
    return set(output.split("\0")) - {""}


async def original_deletions(repo: Repository, state: OperationState, sha: str) -> set[str]:
    """The files which the change being committed had deleted before Gait or the user touched it."""
    if state.kind == "revert":
        return set()
    if state.kind == "merge":
        return await deleted_paths(repo, (f"HEAD...{state.source_head}",))
    if not (await repo.log(sha, 1))[0].parents:
        return set()
    return await deleted_paths(repo, (f"{sha}^1", sha))


async def settle_markers(
    repo: Repository, state: OperationState, sha: str, message: str, *, confirmed: bool,
) -> MemoryCheck:
    """Complete the message of step `sha` before committing it.

    Raises `MemoryReview` if a deletion is new to this commit, unless `confirmed` answers the review of exactly these files.
    """
    check = await check_message(repo, message)
    if not check.result.missing:
        return check
    deleted = await original_deletions(repo, state, sha)
    added = tuple(item for item in check.result.missing if not set(item.paths) <= deleted)
    digest = check.result.digest
    if added and state.memory_confirmed != digest:
        if not confirmed or state.memory_review != digest:
            state.memory_review = digest
            paths = [path for item in added for path in item.paths]
            diff = await repo.git.text(
                "--literal-pathspecs", "diff", "--cached", "--no-renames", "--no-ext-diff", "--no-textconv", "--", *paths,
            )
            raise MemoryReview(added, diff)
        state.memory_confirmed = digest
    return check
