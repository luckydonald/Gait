"""Turn the walkthrough repository into one whose commits carry the trailers the base repository's hook rejects."""

import shlex
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from gait.core.commit_trailers import TRAILER_SCRIPT
from tests.fixtures.demo_repo import DemoRepo, commit, git, write

SESSION = "Claude-Session: https://claude.ai/code/session_1"
AUTHOR = "Co-Authored-By: Claude <noreply@anthropic.com>"
FEATURE = "trailer-feature"
CONFLICT = "shared.txt"


@dataclass(frozen=True, slots=True)
class TrailerRepo:
    demo: DemoRepo

    @property
    def main(self) -> Path:
        return self.demo.main

    def message(self, ref: str = "HEAD") -> str:
        return git(self.main, self.demo.env, "log", "-1", "--format=%B", ref).rstrip("\n")

    def branch(self, *messages: str, conflict: bool = False) -> None:
        """Commit one change per message to a new branch and let `deploy4` move on, then switch back."""
        env = self.demo.env
        git(self.main, env, "switch", "-c", FEATURE)
        for index, message in enumerate(messages):
            path = CONFLICT if conflict and not index else f"feature-{index}.txt"
            commit(self.main, env, message, {path: "feature\n"})
        git(self.main, env, "switch", "deploy4")
        commit(self.main, env, "Move on", {CONFLICT if conflict else "unrelated.txt": "deploy\n"})

    def install_hook(self) -> None:
        """Reject the trailers, like the base repository's commit-msg hook."""
        hook = self.main / ".git/hooks/commit-msg"
        hook.write_text(
            f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -B {shlex.quote(TRAILER_SCRIPT.as_posix())} "$1"\n',
            encoding="utf-8",
        )
        hook.chmod(0o755)


def build_trailer_repo(demo: DemoRepo) -> TrailerRepo:
    target = demo.main / TRAILER_SCRIPT
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(Path(__file__).resolve().parents[2] / TRAILER_SCRIPT, target)
    write(demo.main, CONFLICT, "base\n")
    git(demo.main, demo.env, "add", "--", TRAILER_SCRIPT.as_posix(), CONFLICT)
    git(demo.main, demo.env, "commit", "-m", "Add the trailer hook")
    return TrailerRepo(demo)
