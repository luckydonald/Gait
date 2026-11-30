"""Turn the walkthrough repository into one with memory files and the base repository's deletion marker hook."""

import shlex
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from gait.core.memory_markers import MARKER_SCRIPT
from tests.fixtures.demo_repo import DemoRepo, commit, git, write

NOTE = "ai/memory/note.md"
OTHER = "ai/°base/memory/other.md"
NOTE_MARKER = "Deleted Memory: note.md"
OTHER_MARKER = "Deleted Memory: other.md"
FEATURE = "memory-feature"
CONFLICT = "shared.txt"


def delete(checkout: Path, env: dict[str, str], *paths: str) -> None:
    git(checkout, env, "rm", "-q", "--", *paths)


@dataclass(frozen=True, slots=True)
class MemoryRepo:
    demo: DemoRepo

    @property
    def main(self) -> Path:
        return self.demo.main

    def message(self, ref: str = "HEAD") -> str:
        return git(self.main, self.demo.env, "log", "-1", "--format=%B", ref).rstrip("\n")

    def branch(self, change: Callable[[Path], None], *, conflict: bool = False) -> None:
        """Commit `change` to a new branch and let `deploy4` move on, then switch back."""
        env = self.demo.env
        git(self.main, env, "switch", "-c", FEATURE)
        change(self.main)
        if conflict:
            write(self.main, CONFLICT, "feature\n")
        git(self.main, env, "add", "--all")
        git(self.main, env, "commit", "--allow-empty", "-m", "Change the memories")
        git(self.main, env, "switch", "deploy4")
        commit(self.main, env, "Move on", {CONFLICT if conflict else "unrelated.txt": "deploy\n"})

    def forget_note(self, *, conflict: bool = False) -> None:
        """A branch whose commit deletes a memory without the marker."""
        self.branch(lambda checkout: delete(checkout, self.demo.env, NOTE), conflict=conflict)

    def install_hook(self) -> None:
        """Require the markers, like the base repository's commit-msg hook."""
        hook = self.main / ".git/hooks/commit-msg"
        hook.write_text(
            f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -B {shlex.quote(MARKER_SCRIPT.as_posix())} "$1"\n',
            encoding="utf-8",
        )
        hook.chmod(0o755)


def build_memory_repo(demo: DemoRepo) -> MemoryRepo:
    target = demo.main / MARKER_SCRIPT
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(Path(__file__).resolve().parents[2] / MARKER_SCRIPT, target)
    for path in (NOTE, OTHER):
        write(demo.main, path, f"{path}\n")
    write(demo.main, CONFLICT, "base\n")
    git(demo.main, demo.env, "add", "--", MARKER_SCRIPT.as_posix(), NOTE, OTHER, CONFLICT)
    git(demo.main, demo.env, "commit", "-m", "Add the memories")
    return MemoryRepo(demo)
