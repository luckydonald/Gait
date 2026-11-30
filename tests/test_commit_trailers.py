"""Remove the trailer lines which the base repository's hook rejects while Gait commits."""

import shlex
import sys
from pathlib import Path
from subprocess import CalledProcessError

import pytest

from gait.cli import command, main
from gait.core.commit_trailers import TRAILER_SCRIPT, TrailerReview
from gait.core.continuation import continue_operation
from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError
from gait.core.memory_markers import MARKER_SCRIPT
from gait.core.operation import OperationError
from gait.core.sequencer import RunControl, Sequencer
from gait.core.state import CommitEdit, OperationKind
from tests.fixtures.demo_repo import DemoRepo, git, write
from tests.fixtures.memory_repo import NOTE, NOTE_MARKER, build_memory_repo
from tests.fixtures.trailer_repo import AUTHOR, CONFLICT, FEATURE, SESSION, TrailerRepo, build_trailer_repo
from tests.test_sequencer import plan_for

MARKED = f"Add a feature\n\nWith a body.\n\n{AUTHOR}\n{SESSION}"
CLEAN = "Add a feature\n\nWith a body."


@pytest.fixture
def trailer_repo(isolated_demo: DemoRepo) -> TrailerRepo:
    return build_trailer_repo(isolated_demo)


async def start(
    trailers: TrailerRepo, kind: OperationKind = "rebase", edit: CommitEdit | None = None,
) -> Sequencer:
    sequencer = Sequencer(await Repository.open(trailers.main))
    plan = await plan_for(sequencer.repo, kind, FEATURE)
    await sequencer.start(plan, {plan.commits[0].sha: edit} if edit else None)
    return sequencer


async def stop_for_review(trailers: TrailerRepo, *messages: str, kind: OperationKind = "rebase") -> Sequencer:
    trailers.branch(*(messages or (MARKED,)))
    trailers.install_hook()
    sequencer = await start(trailers, kind)
    with pytest.raises(TrailerReview):
        await sequencer.advance()
    return sequencer


@pytest.mark.parametrize("kind", ["rebase", "cherry-pick"])
async def test_rejected_commit_stops_until_confirmed(trailer_repo: TrailerRepo, kind: OperationKind) -> None:
    sequencer = await stop_for_review(trailer_repo, kind=kind)
    state = sequencer.active_state()
    assert state.phase == "committing" and state.trailer_review and SESSION in state.last_error
    assert git(state.worktree, trailer_repo.demo.env, "rev-parse", "HEAD") == state.step_head
    with pytest.raises(TrailerReview) as review:
        await continue_operation(sequencer.repo)
    assert review.value.removed == (AUTHOR, SESSION)
    assert review.value.message == f"{CLEAN}\n" and not review.value.more

    result = await continue_operation(sequencer.repo, trailer_choice="remove")

    assert result.after.phase == "completed" and not result.after.trailer_review
    assert list(result.after.trailers_removed.values()) == [[AUTHOR, SESSION]]
    assert trailer_repo.message() == CLEAN


async def test_merge_message_with_trailers_is_reviewed(trailer_repo: TrailerRepo) -> None:
    trailer_repo.branch("Add a feature")
    trailer_repo.install_hook()
    sequencer = await start(trailer_repo, "merge")
    state = sequencer.active_state()
    state.edits["merge"] = CommitEdit(message=f"Merge it\n\n{SESSION}\n")
    sequencer.store.save_operation(state)
    with pytest.raises(TrailerReview) as review:
        await sequencer.advance()
    assert not review.value.more

    await continue_operation(sequencer.repo, trailer_choice="remove")

    assert trailer_repo.message() == "Merge it"


async def test_each_commit_is_reviewed_on_its_own(trailer_repo: TrailerRepo) -> None:
    sequencer = await stop_for_review(trailer_repo, f"One\n\n{SESSION}", "Two", f"Three\n\n{SESSION}")

    with pytest.raises(TrailerReview) as review:
        await continue_operation(sequencer.repo, trailer_choice="remove")

    assert sequencer.active_state().index == 2 and not review.value.more
    result = await continue_operation(sequencer.repo, trailer_choice="remove")
    assert result.after.phase == "completed" and len(result.after.trailers_removed) == 2
    assert [trailer_repo.message(f"HEAD~{index}") for index in range(3)] == ["Three", "Two", "One"]


async def test_removing_all_covers_the_further_commits(trailer_repo: TrailerRepo) -> None:
    sequencer = await stop_for_review(trailer_repo, f"One\n\n{SESSION}", f"Two\n\n{AUTHOR}")
    with pytest.raises(TrailerReview) as review:
        await continue_operation(sequencer.repo)
    assert review.value.more

    result = await continue_operation(sequencer.repo, trailer_choice="remove-all")

    assert result.after.phase == "completed" and result.after.trailer_remove_all
    assert list(result.after.trailers_removed.values()) == [[SESSION], [AUTHOR]]
    assert [trailer_repo.message(f"HEAD~{index}") for index in range(2)] == ["Two", "One"]


async def test_choice_without_a_review_removes_nothing(trailer_repo: TrailerRepo) -> None:
    trailer_repo.branch(MARKED)
    sequencer = await start(trailer_repo)

    state = await sequencer.advance(RunControl(trailer_choice="remove-all"))

    assert state.phase == "completed" and not state.trailers_removed
    assert trailer_repo.message() == MARKED


async def test_changed_lines_are_reviewed_again(trailer_repo: TrailerRepo) -> None:
    sequencer = await stop_for_review(trailer_repo)
    state = sequencer.active_state()
    first = state.trailer_review
    state.edits[state.commits[0]] = CommitEdit(message=f"Reworded\n\n{SESSION}\n")
    sequencer.store.save_operation(state)

    with pytest.raises(TrailerReview) as review:
        await continue_operation(sequencer.repo, trailer_choice="remove-all")

    assert review.value.removed == (SESSION,)
    current = sequencer.active_state()
    assert current.trailer_review != first and not current.trailer_remove_all
    await continue_operation(sequencer.repo, trailer_choice="remove")
    assert trailer_repo.message() == "Reworded"


def add_hook(trailers: TrailerRepo, name: str, script: str) -> Path:
    hook = trailers.main / ".git/hooks" / name
    hook.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    hook.chmod(0o755)
    return hook


async def test_confirmation_survives_a_failed_commit(trailer_repo: TrailerRepo) -> None:
    sequencer = await stop_for_review(trailer_repo)
    hook = add_hook(trailer_repo, "pre-commit", "echo broken >&2\nexit 1")
    with pytest.raises(CommandError, match="broken"):
        await continue_operation(sequencer.repo, trailer_choice="remove")
    assert not sequencer.active_state().trailers_removed
    hook.unlink()

    result = await continue_operation(sequencer.repo)

    assert result.after.phase == "completed" and result.after.trailers_removed


async def test_other_failures_are_not_blamed_on_trailers(trailer_repo: TrailerRepo) -> None:
    trailer_repo.branch(MARKED)
    add_hook(trailer_repo, "pre-commit", "echo broken >&2\nexit 1")
    sequencer = await start(trailer_repo)

    with pytest.raises(CommandError, match="broken"):
        await sequencer.advance()

    assert not sequencer.active_state().trailer_review


async def test_memory_marker_and_trailers_of_one_commit(isolated_demo: DemoRepo) -> None:
    memory = build_memory_repo(isolated_demo)
    write(isolated_demo.main, "shared.txt", "memories\n")
    trailers = build_trailer_repo(isolated_demo)
    git(memory.main, isolated_demo.env, "switch", "-c", FEATURE)
    git(memory.main, isolated_demo.env, "rm", "-q", "--", NOTE)
    git(memory.main, isolated_demo.env, "commit", "-m", "Forget", "-m", SESSION)
    git(memory.main, isolated_demo.env, "switch", "deploy4")
    scripts = " && ".join(
        f'{shlex.quote(sys.executable)} -B {shlex.quote(script.as_posix())} "$1"' for script in (TRAILER_SCRIPT, MARKER_SCRIPT)
    )
    add_hook(trailers, "commit-msg", scripts)
    sequencer = Sequencer(await Repository.open(memory.main))
    await sequencer.start(await plan_for(sequencer.repo, "rebase", FEATURE))
    with pytest.raises(TrailerReview):
        await sequencer.advance()

    await continue_operation(sequencer.repo, trailer_choice="remove")

    assert memory.message() == f"Forget\n\n{NOTE_MARKER}"


async def test_shell_continue_shows_the_review_and_takes_the_choice(
    trailer_repo: TrailerRepo, capsys: pytest.CaptureFixture[str],
) -> None:
    await stop_for_review(trailer_repo, f"One\n\n{SESSION}", f"Two\n\n{SESSION}")

    assert await command("continue", trailer_repo.main, "never") == 1
    output = capsys.readouterr().err
    assert f"- {SESSION}" in output and "gait continue --remove-trailers" in output
    assert "gait continue --remove-all-trailers" in output

    assert await command("continue", trailer_repo.main, "never", trailer_choice="remove-all") == 0
    assert f"Removed from the message: {SESSION}." in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["--remove-trailers", "--remove-all-trailers"])
def test_trailer_flags_are_rejected_elsewhere(flag: str) -> None:
    with pytest.raises(SystemExit):
        main(["status", flag])


def stop_git(trailers: TrailerRepo, *args: str) -> None:
    """Leave a Git operation stopped on a resolved conflict."""
    with pytest.raises(CalledProcessError):
        git(trailers.main, trailers.demo.env, *args)
    write(trailers.main, CONFLICT, "resolved\n")
    git(trailers.main, trailers.demo.env, "add", "--", CONFLICT)


@pytest.mark.parametrize("kind", ["merge", "cherry-pick"])
async def test_adopted_operation_asks_before_removing(trailer_repo: TrailerRepo, kind: str) -> None:
    trailer_repo.branch(MARKED, conflict=True)
    if kind == "merge":
        stop_git(trailer_repo, "merge", "-m", MARKED, FEATURE)
    else:
        stop_git(trailer_repo, kind, FEATURE)
    trailer_repo.install_hook()
    repo = await Repository.open(trailer_repo.main)
    with pytest.raises(TrailerReview) as review:
        await continue_operation(repo)
    assert review.value.removed == (AUTHOR, SESSION) and not review.value.more

    result = await continue_operation(repo, trailer_choice="remove")

    assert result.after.phase == "completed" and result.after.trailers_removed
    assert SESSION not in trailer_repo.message() and "With a body." in trailer_repo.message()


@pytest.mark.parametrize("missing", ["base ref", "script"])
async def test_check_only_runs_where_it_belongs(trailer_repo: TrailerRepo, missing: str) -> None:
    trailer_repo.branch(MARKED)
    if missing == "base ref":
        git(trailer_repo.main, trailer_repo.demo.env, "update-ref", "-d", "refs/remotes/base/base")
        trailer_repo.install_hook()
    else:
        git(trailer_repo.main, trailer_repo.demo.env, "rm", "-q", "--", TRAILER_SCRIPT.as_posix())
        git(trailer_repo.main, trailer_repo.demo.env, "commit", "-m", "Remove the script")
        add_hook(trailer_repo, "commit-msg", "echo 'Commit message contains disallowed trailer: x' >&2\nexit 1")
    sequencer = await start(trailer_repo)

    with pytest.raises(CommandError) as failure:
        await sequencer.advance()

    assert "Gait could not" not in str(failure.value)


OLD_SCRIPT = """import sys
REJECTED_TRAILERS = ("Claude-Session",)
sys.exit("rejected") if __name__ == "__main__" else None
"""


@pytest.mark.parametrize(
    "script, expected",
    [
        pytest.param(OLD_SCRIPT, "too old", id="outdated"),
        pytest.param("API_VERSION = 2\nraise_here = 1\n", "version 1", id="newer"),
        pytest.param("raise SystemExit('boom')\n", "SystemExit: boom", id="broken"),
    ],
)
async def test_unusable_script_only_warns(trailer_repo: TrailerRepo, script: str, expected: str) -> None:
    write(trailer_repo.main, TRAILER_SCRIPT.as_posix(), script)
    git(trailer_repo.main, trailer_repo.demo.env, "commit", "-qam", "Change the script")
    trailer_repo.branch(MARKED)
    add_hook(trailer_repo, "commit-msg", "echo rejected >&2\nexit 1")
    sequencer = await start(trailer_repo)

    with pytest.raises(OperationError, match=expected) as failure:
        await sequencer.advance()

    assert "rejected" in str(failure.value) and not sequencer.active_state().trailer_review


async def test_mention_in_the_text_is_left_alone(trailer_repo: TrailerRepo) -> None:
    mention = "Explain\n\nAbout the Claude-Session trailer."
    trailer_repo.branch(f"{mention}\n\n{AUTHOR}")
    trailer_repo.install_hook()
    sequencer = await start(trailer_repo)
    with pytest.raises(TrailerReview) as review:
        await sequencer.advance()
    assert review.value.removed == (AUTHOR,)

    result = await continue_operation(sequencer.repo, trailer_choice="remove")

    assert result.after.phase == "completed"
    assert trailer_repo.message() == mention


MENTION_SCRIPT = """API_VERSION = 1


def check_message(message):
    return {"removed": [], "message": message, "remaining": ["Claude-Session"], "rejection": "rejected"}
"""


async def test_rejection_which_removing_lines_cannot_fix_is_explained(trailer_repo: TrailerRepo) -> None:
    write(trailer_repo.main, TRAILER_SCRIPT.as_posix(), MENTION_SCRIPT)
    git(trailer_repo.main, trailer_repo.demo.env, "commit", "-qam", "Change the script")
    trailer_repo.branch("Explain")
    add_hook(trailer_repo, "commit-msg", "echo rejected >&2\nexit 1")
    sequencer = await start(trailer_repo)

    with pytest.raises(OperationError, match="mentions Claude-Session outside of a trailer line"):
        await sequencer.advance()

    assert not sequencer.active_state().trailer_review
