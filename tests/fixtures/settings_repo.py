"""Turn the walkthrough repository into one built on luckydonald/base, with synced AI tool settings."""

import json
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from tests.fixtures.demo_repo import DemoRepo, commit, git, write

SETTINGS_SCRIPTS = Path("scripts/°base/ai/settings")
SYNC_SCRIPT = SETTINGS_SCRIPTS / "sync.py"
SHARED = "ai/settings/settings.json"
CLAUDE = ".claude/settings.json"
RULES = ".codex/rules/generated.rules"
FEATURE = "settings-feature"
CONFLICT = "shared.txt"


class Permission(BaseModel):
    command: str


class Permissions(BaseModel):
    allow: list[Permission]


class SharedSettings(BaseModel):
    permissions: Permissions


class ClaudePermissions(BaseModel):
    allow: list[str]


class ClaudeSettings(BaseModel):
    permissions: ClaudePermissions


def allow(checkout: Path, command: str) -> None:
    """Add a permission to the Claude settings only, which loses nothing when synced."""
    path = checkout / CLAUDE
    data = json.loads(path.read_text(encoding="utf-8"))
    rules = ClaudeSettings.model_validate(data).permissions.allow
    data["permissions"]["allow"] = [*rules, f"Bash({command})"]
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def forget(checkout: Path, command: str) -> None:
    """Remove a permission from the shared settings only, so that a sync restores it."""
    path = checkout / SHARED
    data = json.loads(path.read_text(encoding="utf-8"))
    permissions = SharedSettings.model_validate(data).permissions.allow
    data["permissions"]["allow"] = [{"type": "bash", "command": item.command} for item in permissions if item.command != command]
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


@dataclass(frozen=True, slots=True)
class SettingsRepo:
    demo: DemoRepo

    @property
    def main(self) -> Path:
        return self.demo.main

    def run_sync(self, checkout: Path, *args: str) -> subprocess.CompletedProcess[str]:
        # `-B` keeps `__pycache__` out of the checkout.
        return subprocess.run(
            [sys.executable, "-B", SYNC_SCRIPT.as_posix(), *args], cwd=checkout, capture_output=True, text=True, check=False,
        )

    def committed_commands(self, ref: str) -> list[str]:
        text = git(self.main, self.demo.env, "show", f"{ref}:{SHARED}")
        return [item.command for item in SharedSettings.model_validate_json(text).permissions.allow]

    def branch(self, change: Callable[[Path], None], *, conflict: bool = False) -> None:
        """Commit `change` to a new branch and let `deploy4` move on, then switch back."""
        env = self.demo.env
        git(self.main, env, "switch", "-c", FEATURE)
        change(self.main)
        if conflict:
            write(self.main, CONFLICT, "feature\n")
        git(self.main, env, "add", "--all")
        git(self.main, env, "commit", "-m", "Change the settings")
        git(self.main, env, "switch", "deploy4")
        commit(self.main, env, "Move on", {CONFLICT if conflict else "other.txt": "deploy\n"})

    def install_hook(self) -> None:
        """Check the settings before each commit, like the base repository's pre-commit hook."""
        hook = self.main / ".git/hooks/pre-commit"
        hook.write_text(
            f"#!/bin/sh\nexec {shlex.quote(sys.executable)} -B {shlex.quote(SYNC_SCRIPT.as_posix())} --check\n",
            encoding="utf-8",
        )
        hook.chmod(0o755)


def build_settings_repo(demo: DemoRepo) -> SettingsRepo:
    source = Path(__file__).resolve().parents[2] / SETTINGS_SCRIPTS
    shutil.copytree(source, demo.main / SETTINGS_SCRIPTS, ignore=shutil.ignore_patterns("__pycache__"))
    shared = {
        "version": 2,
        "hooks": {},
        "permissions": {"allow": [{"type": "bash", "command": command} for command in ("ls", "curl")], "deny": []},
    }
    write(demo.main, SHARED, json.dumps(shared, indent=2) + "\n")
    write(demo.main, ".gitignore", "__pycache__/\n*.local*\n")
    write(demo.main, CONFLICT, "base\n")
    repo = SettingsRepo(demo)
    result = repo.run_sync(demo.main)
    assert result.returncode == 0, result.stderr
    git(demo.main, demo.env, "add", "--all")
    git(demo.main, demo.env, "commit", "-m", "Add the AI tool settings")
    return repo
