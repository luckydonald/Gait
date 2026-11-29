"""Confirmation prompts for shell-driven cleanup."""

import sys

from rich.text import Text

from gait.core.cleanup import prepare_cleanup
from gait.core.git.repo import Repository
from gait.core.paseo import Paseo
from gait.output.continue_text import console_output


async def cleanup_command(repo: Repository, branch: str, color: str) -> int:
    trees = await repo.worktrees()
    primary = await Repository.open(trees[0].path)
    paseo = Paseo.find(primary.root)
    overview = None
    if paseo is not None:
        try:
            overview = await paseo.overview()
        except (OSError, RuntimeError, ValueError, TimeoutError):
            paseo = None
    cleanup = await prepare_cleanup(primary, branch, paseo, overview)
    for number, step in enumerate(cleanup.steps, 1):
        console_output(Text(f"gait: {number}/4 {step.heading}\n  {step.details}"), color)
        if step.skip:
            continue
        console_output(Text("gait: Enter/y confirms, n skips, q stops."), color)
        answer = sys.stdin.readline()
        if not answer or answer.strip().lower() == "q":
            break
        if answer.strip().lower() not in {"", "y", "yes"}:
            continue
        force = False
        if cleanup.may_remove_checkout(step.action):
            dirty = await cleanup.dirty_paths()
            if dirty:
                console_output(Text("gait: deleting the following uncommitted paths: " + ", ".join(str(path) for path in dirty), style="red"), color)
                console_output(Text("gait: enter y again to remove the dirty worktree."), color)
                force = sys.stdin.readline().strip().lower() in {"y", "yes"}
                if not force:
                    continue
        try:
            applied = await cleanup.perform(step.action, force=force)
        except (OSError, RuntimeError, ValueError, TimeoutError) as error:
            console_output(Text(f"gait: {error}", style="red"), color, error=True)
            return 1
        console_output(Text("gait: done." if applied else "gait: skipped."), color)
    return 0
