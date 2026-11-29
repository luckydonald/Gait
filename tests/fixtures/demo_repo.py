"""Build the walkthrough repository from scratch."""

import argparse
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path


def git_environment(home: Path) -> dict[str, str]:
    home.mkdir(parents=True, exist_ok=True)
    return {
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Gait Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@gait.invalid",
        "GIT_COMMITTER_NAME": "Gait Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@gait.invalid",
        "GIT_AUTHOR_DATE": "2025-11-27T12:00:00Z",
        "GIT_COMMITTER_DATE": "2025-11-27T12:00:00Z",
    }


def git(cwd: Path, env: dict[str, str], *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, env=os.environ | env, check=True, text=True, capture_output=True
    )
    return result.stdout.removesuffix("\n")


def write(cwd: Path, path: str, content: str) -> None:
    target = cwd / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def commit(cwd: Path, env: dict[str, str], subject: str, files: dict[str, str]) -> str:
    for path, content in files.items():
        write(cwd, path, content)
    git(cwd, env, "add", "--", *files)
    git(cwd, env, "commit", "-m", subject)
    return git(cwd, env, "rev-parse", "HEAD")


@dataclass(frozen=True, slots=True)
class DemoRepo:
    main: Path
    feature: Path
    env: dict[str, str]
    fork: str
    main_tip: str
    branch_tip: str

    def close(self) -> None:
        if self.feature.exists():
            git(self.main, self.env, "worktree", "remove", "--force", self.feature.as_posix())


def build_demo(path: Path) -> DemoRepo:
    path = path.resolve()
    path.mkdir(parents=True, exist_ok=True)
    main = path / "DockerTgBot"
    feature = path / "DTB-polls"
    if main.exists() or feature.exists():
        raise FileExistsError("The demo checkout paths must be empty")
    main.mkdir()
    env = git_environment(path / "home")
    git(main, env, "init", "--initial-branch=deploy4")
    git(main, env, "config", "user.name", env["GIT_AUTHOR_NAME"])
    git(main, env, "config", "user.email", env["GIT_AUTHOR_EMAIL"])
    root = commit(main, env, "Initial bot", {
        "bot/polls.py": "def prompt() -> str:\n    return 'Poll?'\n",
        "tests/test_polls.py": "from bot.polls import prompt\n\ndef test_prompt():\n    assert prompt() == 'Poll?'\n",
        "ai/prompt.md": "# Prompts\n\nInitial request.\n",
    })
    git(main, env, "switch", "-c", "fixture-base")
    older_base = commit(main, env, "Set up the shared base", {"base.txt": "old base\n"})
    new_base = commit(main, env, "Update the shared base", {"base.txt": "new base\n"})
    git(main, env, "switch", "deploy4")
    commit(main, env, "Configure bot startup", {"bot/start.py": "READY = True\n"})
    git(main, env, "merge", "--no-ff", "-m", "Merge base/base", older_base)
    fork = git(main, env, "rev-parse", "HEAD")
    git(main, env, "update-ref", "refs/remotes/base/base", new_base)
    git(main, env, "branch", "-D", "fixture-base")
    git(main, env, "branch", "fix/login", root)
    git(main, env, "worktree", "add", "-b", "feature/polls", feature.as_posix(), fork)
    try:
        commit(feature, env, "Add poll types", {"bot/poll_types.py": "TYPES = ('single', 'multiple')\n"})
        commit(feature, env, "Add poll UI", {"bot/poll_ui.py": "BUTTON = 'Vote'\n"})
        commit(feature, env, "Update poll text", {
            "bot/polls.py": "def prompt() -> str:\n    return 'What do you think?'\n",
            "tests/test_polls.py": "from bot.polls import prompt\n\ndef test_prompt():\n    assert prompt() == 'What do you think?'\n",
            "ai/prompt.md": "# Prompts\n\nInitial request.\n\nBranch prompt.\n",
        })
        branch_tip = commit(feature, env, "Document polls", {"polls.md": "# Polls\n"})
        commit(main, env, "ai: updated prompt", {"ai/prompt.md": "# Prompts\n\nInitial request.\n\nMain prompt.\n"})
        commit(main, env, "Fix poll wording", {
            "bot/polls.py": "def prompt() -> str:\n    return 'Cast your vote'\n",
            "tests/test_polls.py": "from bot.polls import prompt\n\ndef test_prompt():\n    assert prompt() == 'Cast your vote'\n",
        })
        main_tip = commit(main, env, "Fix /start for groups", {"bot/start.py": "READY = True\nGROUPS = True\n"})
    except BaseException:
        git(main, env, "worktree", "remove", "--force", feature.as_posix())
        raise
    return DemoRepo(main, feature, env, fork, main_tip, branch_tip)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    demo = build_demo(args.directory)
    print(demo.main)


if __name__ == "__main__":
    main()
