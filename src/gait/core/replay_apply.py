"""Apply one planned patch and record prompt-log auto-resolutions."""

import asyncio
from pathlib import Path

from gait.core.conflicts.files import file_digest
from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError
from gait.core.operation import OperationError
from gait.core.prompt_merge import is_prompt_log, merge_prompts
from gait.core.roles import GitStage
from gait.core.state import CommitEdit, OperationState

MERGE_MESSAGE = "merge"


def index_key(stage: GitStage, path: Path) -> str:
    return f":{stage.value}:{path.as_posix()}"


async def auto_resolve_prompts(repo: Repository, paths: tuple[Path, ...]) -> dict[str, int]:
    resolved: dict[str, int] = {}
    for path in paths:
        if not is_prompt_log(path):
            continue
        original = repo.root / path
        if not original.is_file() or original.is_symlink():
            continue
        base, main, branch = await asyncio.gather(
            *(repo.git.run("show", index_key(stage, path), check=False) for stage in GitStage)
        )
        if main.returncode or branch.returncode:
            continue
        merged = merge_prompts(base.text if not base.returncode else "", main.text, branch.text)
        original.write_bytes(merged.text.encode("utf-8", errors="surrogateescape"))
        if merged.conflicts == 0:
            await repo.git.run("--literal-pathspecs", "add", "--", path.as_posix())
            resolved[path.as_posix()] = merged.appended_lines
    return resolved


async def retry_prompts(repo: Repository, state: OperationState, sha: str) -> None:
    """Auto-merge prompt logs of a stopped step again, as long as nobody touched them since the pause."""
    candidates: list[Path] = []
    for path in (await repo.status()).unmerged:
        recorded = state.pause_files.get(path.as_posix())
        if not is_prompt_log(path) or recorded is None:
            continue
        try:
            current = file_digest(repo, path)
        except (OSError, OperationError):
            continue
        if current == recorded:
            candidates.append(path)
    if notes := await auto_resolve_prompts(repo, tuple(candidates)):
        state.prompt_notes.setdefault(sha, {}).update(notes)


async def apply_step(repo: Repository, state: OperationState, sha: str) -> tuple[tuple[Path, ...], dict[str, int]]:
    status = await repo.status()
    pending = any(entry.index not in {".", "?"} for entry in status.entries) or (repo.git_dir / "MERGE_HEAD").exists()
    if not pending:
        if status.dirty:
            raise OperationError("The replay checkout changed before applying the saved step.")
        if state.kind == "merge":
            args = ("merge", "--no-ff", "--no-commit", state.source_head)
        else:
            commits = await repo.log(sha, 1)
            mainline = ("-m", "1") if len(commits[0].parents) > 1 else ()
            args = ("cherry-pick", "--no-commit", *mainline, sha)
        result = await repo.git.run("-c", "merge.conflictStyle=diff3", *args, check=False)
        status = await repo.status()
        if result.returncode and not status.unmerged:
            raise CommandError(result)
    notes = await auto_resolve_prompts(repo, status.unmerged)
    return (await repo.status()).unmerged, notes


def step_edit(state: OperationState, sha: str) -> CommitEdit:
    return state.edits.get(MERGE_MESSAGE if state.kind == "merge" else sha, CommitEdit())


async def commit_message(repo: Repository, state: OperationState, sha: str) -> str:
    """The message of step `sha`, either edited by the user or taken from the original commit."""
    edit = step_edit(state, sha)
    if edit.message is not None:
        return edit.message
    if state.kind == "merge":
        return f"Merge branch ‘{state.branch}’ into {state.destination}\n"
    return await repo.git.text("show", "-s", "--format=format:%B", sha, "--")


async def commit_step(repo: Repository, state: OperationState, sha: str, message: str) -> str:
    edit = step_edit(state, sha)
    env: dict[str, str] = {}
    if state.kind != "merge":
        commit = (await repo.log(sha, 1))[0]
        env = {"GIT_AUTHOR_NAME": commit.author, "GIT_AUTHOR_EMAIL": commit.email, "GIT_AUTHOR_DATE": commit.authored_at}
    overrides = {
        "GIT_AUTHOR_NAME": edit.author_name,
        "GIT_AUTHOR_EMAIL": edit.author_email,
        "GIT_AUTHOR_DATE": edit.author_date,
        "GIT_COMMITTER_NAME": edit.committer_name,
        "GIT_COMMITTER_EMAIL": edit.committer_email,
        "GIT_COMMITTER_DATE": edit.committer_date,
    }
    env.update({key: value for key, value in overrides.items() if value is not None})
    args = ["commit", "--allow-empty", "--allow-empty-message", "--cleanup=verbatim", "--file=-"]
    payload = message if message.endswith("\n") else message + "\n"
    await repo.git.run(*args, input_data=payload.encode("utf-8", errors="surrogateescape"), env=env)
    return await repo.resolve("HEAD")
