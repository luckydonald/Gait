"""Offer to remove the trailer lines which the commit message hook of luckydonald/base rejects.

The checkout's own hook script decides which lines those are.
Gait imports it from there, and a script which is missing, outdated or broken only produces a warning.
"""

import contextlib
import inspect
import io
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gait.core.base_scripts import api_function, load_script, uses_base
from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError
from gait.core.operation import OperationError
from gait.core.state import OperationState

TRAILER_SCRIPT = Path("scripts/°base/git/hooks/commit/reject_co_authored_by.py")
API_VERSION = 1
WARNING = "Gait could not offer to remove the trailer lines"

type TrailerChoice = Literal["remove", "remove-all"]


class TrailerCheck(BaseModel):
    model_config = ConfigDict(frozen=True)

    removed: tuple[str, ...]
    message: str
    remaining: tuple[str, ...]
    rejection: str = Field(min_length=1)

    def digest(self, sha: str) -> str:
        """Identifies the lines which would be removed from the message of one commit."""
        data = "\0".join((sha, *self.removed))
        return sha256(data.encode("utf-8", errors="surrogatepass")).hexdigest()


@dataclass(frozen=True, slots=True)
class TrailerLookup:
    """The script's answer, or why there is none."""

    result: TrailerCheck | None = None
    warning: str = ""


@dataclass(frozen=True, slots=True)
class TrailerEdit:
    message: str
    removed: tuple[str, ...] = ()


class TrailerReview(OperationError):
    """The hook rejected the commit message, and removing some of its lines would fix that."""

    def __init__(self, check: TrailerCheck, *, more: bool) -> None:
        lines = "\n".join(f"  {line}" for line in check.removed)
        super().__init__(f"The commit message hook rejects these lines. Gait can remove them.\n{lines}")
        self.removed = check.removed
        self.message = check.message
        self.more = more
        """Further commits follow, so the answer can cover them too."""


def call_script(root: Path, message: str) -> TrailerLookup:
    with contextlib.redirect_stdout(io.StringIO()), load_script(root / TRAILER_SCRIPT) as script:
        if not hasattr(script, "API_VERSION"):
            trailers: tuple[str, ...] = getattr(script, "REJECTED_TRAILERS", ())
            outdated = any(trailer in message for trailer in trailers)
            return TrailerLookup(warning=f"{WARNING}: this checkout's script is too old. Update base/base." if outdated else "")
        function = api_function(script, API_VERSION, "check_message")
        inspect.signature(function).bind(message)
        result: object = function(message)
    return TrailerLookup(TrailerCheck.model_validate(result))


async def check_trailers(repo: Repository, message: str) -> TrailerLookup:
    """Ask the checkout's hook script about `message`. Other repositories get an empty answer."""
    try:
        if not (repo.root / TRAILER_SCRIPT).is_file() or not await uses_base(repo):
            return TrailerLookup()
        return call_script(repo.root, message)
    except (Exception, SystemExit) as error:
        return TrailerLookup(warning=f"{WARNING}: {type(error).__name__}: {error}")


async def settle_trailers(
    repo: Repository, state: OperationState, sha: str, message: str, choice: TrailerChoice | None,
) -> TrailerEdit:
    """Remove the trailer lines from the message of step `sha`, as far as the user agreed to that.

    `choice` answers the review stored in `state`, and only counts while the same lines would be removed.
    """
    answered = choice is not None and bool(state.trailer_review)
    if not (answered or state.trailer_confirmed or state.trailer_remove_all):
        return TrailerEdit(message)
    check = (await check_trailers(repo, message)).result
    if check is None or not check.removed:
        return TrailerEdit(message)
    digest = check.digest(sha)
    if choice is not None and state.trailer_review == digest:
        state.trailer_confirmed = digest
        state.trailer_remove_all = state.trailer_remove_all or choice == "remove-all"
    if state.trailer_remove_all or state.trailer_confirmed == digest:
        return TrailerEdit(check.message, check.removed)
    return TrailerEdit(message)


async def review_rejection(
    repo: Repository, state: OperationState, sha: str, message: str, failure: CommandError, *, more: bool,
) -> str:
    """Find out whether the commit failed because of trailers in `message`.

    Raises `TrailerReview` if removing lines gets the message past the hook.
    Otherwise returns a warning to show with the failure, which may be empty.
    """
    lookup = await check_trailers(repo, message)
    check = lookup.result
    if check is None:
        return lookup.warning
    result = failure.result
    if check.rejection not in result.error_text and check.rejection not in result.text:
        return ""
    if check.remaining:
        names = ", ".join(check.remaining)
        return f"{WARNING}: the message mentions {names} outside of a trailer line."
    if not check.removed:
        return ""
    state.trailer_review = check.digest(sha)
    raise TrailerReview(check, more=more) from failure
