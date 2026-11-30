"""Command-line entry point for Gait."""

import asyncio
import sys
from argparse import ArgumentParser
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path

from rich.text import Text

from gait.core.abort import abort_operation
from gait.core.continuation import NoOperation, continue_operation, pending_sha, prepare_handoff, read_status
from gait.core.git.repo import Repository
from gait.core.commit_trailers import TrailerChoice, TrailerReview
from gait.core.memory_markers import MemoryReview
from gait.core.replay_worktrees import DestinationMoved
from gait.core.sequencer import Sequencer
from gait.core.settings_sync import SettingsChoice, SettingsReview
from gait.core.state import StateStore
from gait.output.cleanup_text import cleanup_command
from gait.output.continue_text import (
    console_output, continuation_report, destination_moved_report, memory_review_report, no_terminal, save_handoff,
    settings_review_report, status_report, trailer_review_report,
)

COMMANDS = {"continue", "resolve", "abort", "status"}


async def abort(path: Path, color: str = "auto") -> int:
    return await command("abort", path, color)


async def command(
    action: str, path: Path, color: str, *, restack: bool = False, settings_choice: SettingsChoice | None = None,
    confirm_memory: bool = False, trailer_choice: TrailerChoice | None = None,
) -> int:
    try:
        repo = await Repository.open(path)
        if action == "abort":
            report = await abort_operation(repo)
            console_output(Text(f"gait: {report.message}"), color)
            return 0
        if action == "status":
            state, paths = await read_status(repo)
            console_output(status_report(state, paths), color)
            return 0
        before_restack = None
        if restack:
            sequencer = Sequencer(repo)
            before_restack = sequencer.store.load_operation()
            await sequencer.restack()
        result = await continue_operation(
            repo, settings_choice, confirm_memory=confirm_memory, trailer_choice=trailer_choice,
        )
        if before_restack is not None:
            result = replace(result, before=before_restack)
        output = continuation_report(result)
        if result.after.phase == "conflict":
            state, paths = result.after, result.unresolved
            if state.draft_step != pending_sha(state):
                state, paths = await prepare_handoff(repo)
            output.append("\n").append_text(save_handoff(state, paths, StateStore(repo), repo.root))
        console_output(output, color)
        return int(bool(result.unresolved))
    except NoOperation as error:
        console_output(Text(f"gait: {error}", style="red"), color, error=True)
        return 2
    except DestinationMoved as error:
        console_output(destination_moved_report(error, path), color, error=True)
        return 1
    except SettingsReview as error:
        console_output(settings_review_report(error, path), color, error=True)
        return 1
    except MemoryReview as error:
        console_output(memory_review_report(error, path), color, error=True)
        return 1
    except TrailerReview as error:
        console_output(trailer_review_report(error, path), color, error=True)
        return 1
    except (OSError, RuntimeError, ValueError) as error:
        console_output(Text(f"gait: {error}", style="red"), color, error=True)
        return 1


async def terminal_error(path: Path, color: str) -> int:
    try:
        repo = await Repository.open(path)
        state, _ = await read_status(repo)
    except (OSError, RuntimeError, ValueError):
        state = None
    console_output(no_terminal(state), color, error=True)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(prog="gait", description="Git operations and conflict resolution in your terminal")
    parser.add_argument("--version", action="version", version=f"gait {version('gait')}")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto", help="color for console output")
    parser.add_argument("--restack", action="store_true", help="replay resolved commits onto a moved destination (continue only)")
    settings = parser.add_mutually_exclusive_group()
    settings.add_argument(
        "--sync-settings", dest="settings_choice", action="store_const", const="apply",
        help="apply the reviewed AI settings sync (continue only)",
    )
    settings.add_argument(
        "--skip-settings-sync", dest="settings_choice", action="store_const", const="skip",
        help="commit without the reviewed AI settings sync (continue only)",
    )
    parser.add_argument(
        "--confirm-memory-deletion", action="store_true",
        help="commit the reviewed memory deletions with their markers (continue only)",
    )
    trailers = parser.add_mutually_exclusive_group()
    trailers.add_argument(
        "--remove-trailers", dest="trailer_choice", action="store_const", const="remove",
        help="remove the reviewed trailer lines from this commit message (continue only)",
    )
    trailers.add_argument(
        "--remove-all-trailers", dest="trailer_choice", action="store_const", const="remove-all",
        help="remove them from this and all further commits of the operation (continue only)",
    )
    parser.add_argument("action", nargs="?", help="checkout path or continue, resolve, abort, status, cleanup")
    parser.add_argument("argument", nargs="?", help="checkout path for a command, or branch for cleanup")
    arguments = parser.parse_intermixed_args(argv)
    action = arguments.action
    if arguments.restack and action != "continue":
        parser.error("--restack requires gait continue")
    settings_choice: SettingsChoice | None = arguments.settings_choice
    if settings_choice and action != "continue":
        parser.error("--sync-settings and --skip-settings-sync require gait continue")
    confirm_memory: bool = arguments.confirm_memory_deletion
    if confirm_memory and action != "continue":
        parser.error("--confirm-memory-deletion requires gait continue")
    trailer_choice: TrailerChoice | None = arguments.trailer_choice
    if trailer_choice and action != "continue":
        parser.error("--remove-trailers and --remove-all-trailers require gait continue")
    color = arguments.color
    argument = arguments.argument
    cleanup_branch = None
    if action == "cleanup":
        if not argument:
            parser.error("cleanup requires a branch name")
        cleanup_branch = argument
        path = Path.cwd()
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            return asyncio.run(run_cleanup(path, cleanup_branch, color))
    elif action in COMMANDS:
        path = Path(argument) if argument else Path.cwd()
        if action != "resolve":
            return asyncio.run(command(
                action, path, color, restack=arguments.restack, settings_choice=settings_choice, confirm_memory=confirm_memory,
                trailer_choice=trailer_choice,
            ))
    else:
        if argument is not None:
            parser.error("provide at most one checkout path")
        path = Path(action) if action else Path.cwd()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return asyncio.run(terminal_error(path, color))

    from gait.ui.app import GaitApp

    app = GaitApp(path, resume_prompt=True, resolve=action == "resolve", cleanup_branch=cleanup_branch)
    app.run()
    if app.exit_output is not None:
        console_output(app.exit_output, color)
    return app.return_code or 0


async def run_cleanup(path: Path, branch: str, color: str) -> int:
    try:
        repo = await Repository.open(path)
        return await cleanup_command(repo, branch, color)
    except (OSError, RuntimeError, ValueError) as error:
        console_output(Text(f"gait: {error}", style="red"), color, error=True)
        return 1
