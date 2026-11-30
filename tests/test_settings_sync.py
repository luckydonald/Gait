"""Sync the AI tool settings of base repositories while Gait commits."""

import os
import sys
from functools import partial
from pathlib import Path
from subprocess import CalledProcessError

import pytest

from gait.cli import command, main
from gait.core.continuation import continue_operation
from gait.core.git.repo import Repository
from gait.core.git.runner import CommandError
from gait.core.operation import OperationError
from gait.core.sequencer import Sequencer
from gait.core.settings_sync import SYNC_LIBRARY, SettingsReview, sync_settings
from gait.core.state import OperationKind
from tests.fixtures.demo_repo import DemoRepo, git, write
from tests.fixtures.settings_repo import CLAUDE, CONFLICT, FEATURE, RULES, SHARED, SettingsRepo, allow, build_settings_repo, forget
from tests.test_sequencer import plan_for


@pytest.fixture
def settings_repo(isolated_demo: DemoRepo) -> SettingsRepo:
    return build_settings_repo(isolated_demo)


async def start(settings: SettingsRepo, kind: OperationKind = "rebase") -> Sequencer:
    sequencer = Sequencer(await Repository.open(settings.main))
    await sequencer.start(await plan_for(sequencer.repo, kind, FEATURE))
    return sequencer


def assert_synced(settings: SettingsRepo, *commands: str) -> None:
    assert set(commands) <= set(settings.committed_commands("HEAD"))
    assert not git(settings.main, settings.demo.env, "status", "--porcelain")
    check = settings.run_sync(settings.main, "--check")
    assert check.returncode == 0, check.stdout


@pytest.mark.parametrize("kind", ["rebase", "merge", "cherry-pick"])
async def test_replay_syncs_lossless_drift(settings_repo: SettingsRepo, kind: OperationKind) -> None:
    settings_repo.branch(partial(allow, command="make"))
    settings_repo.install_hook()
    sequencer = await start(settings_repo, kind)

    state = await sequencer.advance()

    assert state.phase == "completed"
    [synced] = state.settings_synced.values()
    assert {SHARED, RULES} <= set(synced)
    assert_synced(settings_repo, "ls", "curl", "make")
    assert "make" in git(settings_repo.main, settings_repo.demo.env, "show", f"HEAD:{RULES}")


async def test_continue_stages_the_unstaged_output_of_a_manual_sync(settings_repo: SettingsRepo) -> None:
    settings_repo.branch(partial(allow, command="make"), conflict=True)
    settings_repo.install_hook()
    sequencer = await start(settings_repo)
    state = await sequencer.advance()
    assert state.phase == "conflict"
    write(state.worktree, CONFLICT, "resolved\n")
    git(state.worktree, settings_repo.demo.env, "add", "--", CONFLICT)
    assert settings_repo.run_sync(state.worktree).returncode == 0

    result = await continue_operation(sequencer.repo)

    assert result.after.phase == "completed"
    assert_synced(settings_repo, "make")


async def test_continue_stages_a_fix_next_to_a_stale_staged_file(settings_repo: SettingsRepo) -> None:
    """The reported failure: the resolved rules file is staged, its synced version is not."""
    synced = (settings_repo.main / RULES).read_text(encoding="utf-8")

    def reorder(checkout: Path) -> None:
        lines = (checkout / RULES).read_text(encoding="utf-8").splitlines(keepends=True)
        curl = next(line for line in lines if '"curl"' in line)
        lines.remove(curl)
        lines.insert(2, curl)
        write(checkout, RULES, "".join(lines))

    settings_repo.branch(reorder, conflict=True)
    settings_repo.install_hook()
    sequencer = await start(settings_repo)
    state = await sequencer.advance()
    write(state.worktree, CONFLICT, "resolved\n")
    git(state.worktree, settings_repo.demo.env, "add", "--", CONFLICT)
    write(state.worktree, RULES, synced)

    result = await continue_operation(sequencer.repo)

    assert result.after.phase == "completed"
    assert git(settings_repo.main, settings_repo.demo.env, "show", f"HEAD:{RULES}") == synced.removesuffix("\n")
    assert_synced(settings_repo)


def stop_git_rebase(settings: SettingsRepo) -> None:
    """Leave a `git rebase` stopped on a resolved conflict."""
    main_path, env = settings.main, settings.demo.env
    git(main_path, env, "switch", FEATURE)
    with pytest.raises(CalledProcessError, match="rebase"):
        git(main_path, env, "rebase", "deploy4")
    write(main_path, CONFLICT, "resolved\n")
    git(main_path, env, "add", "--", CONFLICT)


async def test_adopted_git_rebase_syncs_before_continuing(settings_repo: SettingsRepo) -> None:
    settings_repo.branch(partial(allow, command="make"), conflict=True)
    stop_git_rebase(settings_repo)
    settings_repo.install_hook()

    result = await continue_operation(await Repository.open(settings_repo.main))

    assert result.after.phase == "completed"
    assert result.after.settings_synced
    assert_synced(settings_repo, "make")


async def test_adopted_git_rebase_waits_for_a_lossy_sync(settings_repo: SettingsRepo) -> None:
    settings_repo.branch(partial(forget, command="curl"), conflict=True)
    stop_git_rebase(settings_repo)
    repo = await Repository.open(settings_repo.main)

    with pytest.raises(SettingsReview):
        await continue_operation(repo)
    result = await continue_operation(repo, "apply")

    assert result.after.phase == "completed"
    assert_synced(settings_repo, "curl")


async def test_adopted_skip_is_not_asked_again_after_a_failed_continue(settings_repo: SettingsRepo) -> None:
    settings_repo.branch(partial(forget, command="curl"), conflict=True)
    main_path, env = settings_repo.main, settings_repo.demo.env
    with pytest.raises(CalledProcessError, match="merge"):
        git(main_path, env, "merge", FEATURE)
    write(main_path, CONFLICT, "resolved\n")
    git(main_path, env, "add", "--", CONFLICT)
    hook = main_path / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\necho rejected >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    repo = await Repository.open(main_path)
    with pytest.raises(SettingsReview):
        await continue_operation(repo)
    for _ in range(2):
        with pytest.raises(CommandError, match="rejected"):
            await continue_operation(repo, "skip")

    hook.unlink()
    result = await continue_operation(repo, "skip")

    assert result.after.phase == "completed"
    assert settings_repo.committed_commands("HEAD") == ["ls"]


async def stop_for_review(settings: SettingsRepo) -> Sequencer:
    settings.branch(partial(forget, command="curl"))
    sequencer = await start(settings)
    with pytest.raises(SettingsReview, match="restored:"):
        await sequencer.advance()
    state = sequencer.active_state()
    assert state.phase == "committing" and state.settings_review and "restored:" in state.last_error
    assert git(state.worktree, settings.demo.env, "rev-parse", "HEAD") == state.step_head
    return sequencer


async def test_lossy_sync_stops_until_applied(settings_repo: SettingsRepo) -> None:
    sequencer = await stop_for_review(settings_repo)
    settings_repo.install_hook()
    with pytest.raises(SettingsReview):
        await continue_operation(sequencer.repo)

    result = await continue_operation(sequencer.repo, "apply")

    assert result.after.phase == "completed" and not result.after.settings_review
    assert_synced(settings_repo, "ls", "curl")


async def test_lossy_sync_can_be_skipped(settings_repo: SettingsRepo) -> None:
    sequencer = await stop_for_review(settings_repo)

    result = await continue_operation(sequencer.repo, "skip")

    assert result.after.phase == "completed" and not result.after.settings_synced
    assert settings_repo.committed_commands("HEAD") == ["ls"]


async def test_changed_sync_result_is_reviewed_again(settings_repo: SettingsRepo) -> None:
    sequencer = await stop_for_review(settings_repo)
    worktree = sequencer.active_state().worktree
    first = sequencer.active_state().settings_review
    forget(worktree, "ls")
    git(worktree, settings_repo.demo.env, "add", "--", SHARED)

    with pytest.raises(SettingsReview):
        await continue_operation(sequencer.repo, "apply")

    assert sequencer.active_state().settings_review != first
    assert (await continue_operation(sequencer.repo, "apply")).after.phase == "completed"
    assert_synced(settings_repo, "ls", "curl")


async def test_shell_continue_shows_the_review_and_takes_the_answer(
    settings_repo: SettingsRepo, capsys: pytest.CaptureFixture[str],
) -> None:
    await stop_for_review(settings_repo)

    assert await command("continue", settings_repo.main, "never") == 1
    output = capsys.readouterr().err
    assert "restored: permissions.allow[]" in output
    assert f"+++ b/{SHARED}" in output
    assert "gait continue --sync-settings" in output and "gait continue --skip-settings-sync" in output

    assert await command("continue", settings_repo.main, "never", settings_choice="apply") == 0
    assert f"Settings synced: {SHARED}" in capsys.readouterr().out


@pytest.mark.parametrize("arguments", [["status", "--sync-settings"], ["continue", "--sync-settings", "--skip-settings-sync"]])
def test_settings_flags_are_rejected_elsewhere(arguments: list[str]) -> None:
    with pytest.raises(SystemExit):
        main(arguments)


async def stage_drift(settings: SettingsRepo) -> Repository:
    allow(settings.main, "make")
    git(settings.main, settings.demo.env, "add", "--", CLAUDE)
    return await Repository.open(settings.main)


async def test_preview_writes_nothing_and_leaves_no_trace(
    settings_repo: SettingsRepo, capsys: pytest.CaptureFixture[str],
) -> None:
    repo = await stage_drift(settings_repo)
    modules = set(sys.modules)
    directory = os.getcwd()
    write_bytecode = sys.dont_write_bytecode

    preview = await sync_settings(repo, apply=False)

    assert not preview.warning and not preview.report.lossy
    assert {SHARED, RULES} <= set(preview.report.committed_paths)
    assert "make" not in (settings_repo.main / SHARED).read_text(encoding="utf-8")
    assert not [name for name in set(sys.modules) - modules if name.startswith("gait_base_script")]
    assert not list(settings_repo.main.rglob("__pycache__"))
    assert (os.getcwd(), sys.dont_write_bytecode) == (directory, write_bytecode)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("missing", ["settings change", "base/base", "script"])
async def test_sync_only_runs_where_it_belongs(settings_repo: SettingsRepo, missing: str) -> None:
    repo = await stage_drift(settings_repo)
    if missing == "settings change":
        git(repo.root, settings_repo.demo.env, "restore", "--staged", "--", CLAUDE)
    elif missing == "base/base":
        git(repo.root, settings_repo.demo.env, "update-ref", "-d", "refs/remotes/base/base")
    else:
        (repo.root / SYNC_LIBRARY).rename(repo.root / "moved")

    result = await sync_settings(repo, apply=True)

    assert not result.report.files and not result.warning
    assert "make" not in (repo.root / SHARED).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("api", "expected"),
    [
        (None, "too old"),
        ("def (", "SyntaxError"),
        ("raise RuntimeError('boom')", "boom"),
        ("import sys\nsys.exit(3)", "SystemExit"),
        ("import missing_dependency", "ModuleNotFoundError"),
        ("API_VERSION = 99", "has 99"),
        ("API_VERSION = 1", "no sync function"),
        ("API_VERSION = 1\ndef sync(root): return {}", "TypeError"),
        ("API_VERSION = 1\ndef sync(root, *, apply): raise KeyError('path')", "KeyError"),
        ("API_VERSION = 1\ndef sync(root, *, apply): return {}", "ValidationError"),
        ("API_VERSION = 1\ndef sync(root, *, apply): return {'files': [{'path': 'x'}]}", "ValidationError"),
    ],
)
async def test_unusable_script_only_warns(settings_repo: SettingsRepo, api: str | None, expected: str) -> None:
    repo = await stage_drift(settings_repo)
    path = repo.root / SYNC_LIBRARY / "api.py"
    if api is None:
        path.unlink()
    else:
        path.write_text(api, encoding="utf-8")
    directory = os.getcwd()

    result = await sync_settings(repo, apply=True)

    assert expected in result.warning and not result.report.files
    assert os.getcwd() == directory
    assert not [name for name in sys.modules if name.startswith("gait_base_script")]


async def test_broken_script_commits_anyway_or_explains_the_failed_hook(settings_repo: SettingsRepo) -> None:
    def break_script(checkout: Path) -> None:
        allow(checkout, "make")
        write(checkout, (SYNC_LIBRARY / "api.py").as_posix(), "raise RuntimeError('broken api')\n")

    settings_repo.branch(break_script)
    settings_repo.install_hook()
    sequencer = await start(settings_repo)
    with pytest.raises(OperationError, match="(?s)out of sync.*broken api"):
        await sequencer.advance()
    assert "broken api" in sequencer.active_state().last_error

    (settings_repo.main / ".git/hooks/pre-commit").unlink()
    state = await sequencer.advance()

    assert state.phase == "completed" and not state.settings_synced
