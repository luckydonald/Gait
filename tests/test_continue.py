"""Shell continuation, stable plain output and saved-operation snapshots."""

import subprocess
import sys
from datetime import datetime
from pathlib import Path
from shlex import quote

import pytest
from rich.text import Text
from textual.app import ComposeResult
from textual.pilot import Pilot
from textual.screen import Screen
from textual.widgets import Static

from gait.core.continuation import continue_operation, prepare_handoff
from gait.core.git.repo import Repository
from gait.core.state import StateStore
from gait.output.continue_text import continuation_report, handoff, no_terminal
from gait.ui.app import GaitApp
from gait.ui.dialogs.resume import ResumeDialog
from tests.fixtures.demo_repo import DemoRepo, commit
from tests.test_conflict_core import start_conflict
from tests.test_conflict_ui import wait_for_overview
from tests.test_navigation import current_screen
from tests.test_navigation import stable_ui as stable_ui
from tests.test_skeleton import SnapCompare

NOW = datetime.fromisoformat("2026-11-28T20:44:00+01:00")


def run_gait(path: Path, *args: str, color: str = "never") -> subprocess.CompletedProcess[str]:
    executable = Path(sys.executable).with_name("gait")
    return subprocess.run([executable, *args, f"--color={color}"], cwd=path, text=True, capture_output=True)


def resolve_files(checkout: Path) -> None:
    (checkout / "bot/polls.py").write_text("def prompt() -> str:\n    return 'resolved in shell'\n", encoding="utf-8")
    (checkout / "tests/test_polls.py").write_text(
        "from bot.polls import prompt\nassert prompt() == 'resolved in shell'\n", encoding="utf-8",
    )


async def test_plain_continue_and_metadata_use_saved_checkpoint(isolated_demo: DemoRepo) -> None:
    await start_conflict(isolated_demo)
    repo = await Repository.open(isolated_demo.main)
    state, unresolved = await prepare_handoff(repo, now=NOW)
    assert len(unresolved) == 2
    store = StateStore(repo)
    assert state.draft_step
    blocked = run_gait(repo.root, "continue")
    assert blocked.returncode == 1 and not blocked.stderr
    assert blocked.stdout.startswith("gait: rebase feature/polls → deploy4, commit 3/4")
    assert "gait: still unresolved:" in blocked.stdout and "bot/polls.py:" in blocked.stdout
    assert "\x1b[" not in blocked.stdout
    assert "\x1b[" in run_gait(repo.root, "continue", color="always").stdout

    without_tty = run_gait(repo.root, "resolve")
    assert without_tty.returncode == 2
    assert without_tty.stderr.startswith("gait: error: no TTY")
    assert "gait: resumable rebase" in without_tty.stderr

    draft = store.message_path
    draft.write_text(
        draft.read_text(encoding="utf-8").replace("Update poll text", "Resolved using console").replace(
            "| Author Name | `Gait Fixture` |", "| Author Name | `Shell Editor` |",
        ),
        encoding="utf-8",
    )
    resolve_files(isolated_demo.feature)
    done = run_gait(repo.root, "continue")
    assert done.returncode == 0 and not done.stderr
    assert "resolved and committed as" in done.stdout
    assert "gait: fast-forwarded deploy4" in done.stdout and "gait: done." in done.stdout
    commits = await repo.log("deploy4", 3)
    assert commits[1].subject == "Resolved using console" and commits[1].author == "Shell Editor"
    assert "completed" in run_gait(repo.root, "status").stdout


async def test_cli_refreshes_draft_only_for_a_new_conflict(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    commit(demo.main, demo.env, "Document polls on destination", {"polls.md": "# Destination polls\n"})
    await start_conflict(demo)
    repo = await Repository.open(demo.main)
    first, _ = await prepare_handoff(repo, now=NOW)
    store = StateStore(repo)
    draft = store.message_path
    edited = draft.read_text(encoding="utf-8").replace("Update poll text", "Edited first draft")
    draft.write_text(edited, encoding="utf-8")
    polls = demo.feature / "bot/polls.py"
    polls.write_text(polls.read_text(encoding="utf-8") + "# partial resolution\n", encoding="utf-8")

    blocked = run_gait(repo.root, "continue")
    assert blocked.returncode == 1 and "still unresolved" in blocked.stdout
    assert str(store.handoff_path) in blocked.stdout
    first_handoff = store.handoff_path.read_text(encoding="utf-8")
    assert f"{demo.feature / 'bot/polls.py'}:" in first_handoff
    assert f"gait continue {quote(str(repo.root))}" in first_handoff
    same = store.load_operation()
    assert same is not None and same.draft_step == first.draft_step
    assert same.pause_files == first.pause_files
    assert draft.read_text(encoding="utf-8") == edited

    resolve_files(demo.feature)
    next_stop = run_gait(repo.root, "continue")
    assert next_stop.returncode == 1 and "polls.md:" in next_stop.stdout
    second = store.load_operation()
    assert second is not None and second.draft_step == demo.branch_tip
    next_handoff = store.handoff_path.read_text(encoding="utf-8")
    assert f"{demo.feature / 'polls.md'}:" in next_handoff
    assert "bot/polls.py" not in next_handoff
    assert str(draft) in next_handoff
    new_draft = draft.read_text(encoding="utf-8")
    assert f"Pending commit {demo.branch_tip}" in new_draft
    assert "Document polls" in new_draft
    draft.write_text(
        new_draft.replace("Document polls", "Resolved documentation").replace(
            "| Author Name | `Gait Fixture` |", "| Author Name | `Second Editor` |",
        ),
        encoding="utf-8",
    )
    (demo.feature / "polls.md").write_text("# Resolved polls\n", encoding="utf-8")
    done = run_gait(repo.root, "continue")
    assert done.returncode == 0, done.stderr
    final = (await repo.log("deploy4", 1))[0]
    assert final.subject == "Resolved documentation" and final.author == "Second Editor"


async def test_cli_offers_restack_and_reports_new_destination(isolated_demo: DemoRepo) -> None:
    demo = isolated_demo
    await start_conflict(demo)
    repo = await Repository.open(demo.main)
    await prepare_handoff(repo, now=NOW)
    premature = run_gait(demo.main, "continue", "--restack")
    assert premature.returncode == 1 and "nothing to replay" in premature.stderr
    new_tip = commit(demo.main, demo.env, "Keep destination work", {"destination.txt": "Keep this\n"})
    resolve_files(demo.feature)

    blocked = run_gait(demo.main, "continue")
    assert blocked.returncode == 1 and not blocked.stdout
    assert blocked.stderr.startswith(f"gait: deploy4 changed since Gait started ({demo.main_tip[:8]} → {new_tip[:8]}, 1 new commit).")
    assert "gait continue --restack" in blocked.stderr and "gait abort" in blocked.stderr
    assert await repo.resolve("feature/polls") == demo.branch_tip

    done = run_gait(demo.main, "continue", "--restack")
    assert done.returncode == 0 and not done.stderr
    assert f"gait: replayed onto the new deploy4 tip {new_tip[:8]}." in done.stdout
    assert "gait: fast-forwarded deploy4" in done.stdout
    assert await repo.resolve("deploy4~4") == new_tip
    assert "resolved in shell" in (demo.main / "bot/polls.py").read_text()


@pytest.mark.parametrize("action", [(), ("abort",), ("resolve",), ("status",), ("cleanup", "feature/polls")])
def test_restack_requires_continue(demo_repo: DemoRepo, action: tuple[str, ...]) -> None:
    result = run_gait(demo_repo.main, *action, "--restack")
    assert result.returncode == 2 and "--restack requires gait continue" in result.stderr


async def test_saved_resume_prompt_returns_to_resolver(stable_ui: DemoRepo) -> None:
    await start_conflict(stable_ui)
    app = GaitApp(stable_ui.main, resume_prompt=True, resolve=True)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert isinstance(current_screen(app), ResumeDialog)
        await pilot.press("enter")
        assert (await wait_for_overview(app, pilot)).session.state.kind == "rebase"


class ConsoleCapture(Screen[None]):
    def __init__(self, text: Text) -> None:
        super().__init__()
        self.text = text

    def compose(self) -> ComposeResult:
        yield Static(self.text)


@pytest.mark.parametrize("screen_id", ["S17", "S18", "S18-done", "S19", "S19-no-tty"])
def test_continue_snapshot(screen_id: str, stable_ui: DemoRepo, snap_compare: SnapCompare) -> None:
    app = GaitApp(stable_ui.main)

    async def drive(pilot: Pilot[None]) -> None:
        await start_conflict(stable_ui)
        repo = await Repository.open(stable_ui.main)
        state, paths = await prepare_handoff(repo, now=NOW)
        app.operation = state
        if screen_id == "S19":
            (stable_ui.feature / "bot/polls.py").write_text("# partially edited from prompt\n", encoding="utf-8")
            await app.show_resume_prompt(state)
            return
        if screen_id == "S17":
            text = handoff(state, paths, StateStore(repo), repo.root)
        elif screen_id == "S19-no-tty":
            text = Text("$ gait\n").append_text(no_terminal(state)).append("\nexit code 2")
        else:
            if screen_id == "S18-done":
                resolve_files(stable_ui.feature)
            report = await continue_operation(repo)
            text = Text("$ gait continue\n").append_text(continuation_report(report))
            text.append(f"\nexit code {int(bool(report.unresolved))}")
        app.push_screen(ConsoleCapture(text))

    assert snap_compare(app, terminal_size=(100, 30), run_before=drive)
