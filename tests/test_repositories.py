"""Repository history is limited, canonical, and safe to read during startup."""

from pathlib import Path

import pytest

from gait.core.repositories import HISTORY_LIMIT, read_repository_history, remember_repository, repository_history_path


def test_recent_repositories_are_distinct_and_most_recent_first(tmp_path: Path) -> None:
    repositories = [tmp_path / f"repo-{index}" for index in range(HISTORY_LIMIT + 1)]
    for repo in repositories:
        remember_repository(repo)
    assert read_repository_history() == list(reversed(repositories[1:]))
    reopened = repositories[3]
    reopened.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(reopened, target_is_directory=True)
    remember_repository(alias)
    assert read_repository_history() == [
        reopened, *(path for path in reversed(repositories[1:]) if path != reopened),
    ]


def test_invalid_or_unwritable_history_is_optional(tmp_path: Path) -> None:
    history = repository_history_path()
    history.parent.mkdir(parents=True)
    history.write_text("invalid JSON")
    assert read_repository_history() == []
    remember_repository(tmp_path)
    assert read_repository_history() == [tmp_path]
    history.unlink()
    history.mkdir()
    remember_repository(tmp_path)
    assert read_repository_history() == []


def test_history_defaults_to_local_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_STATE_HOME")
    assert repository_history_path() == tmp_path / ".local" / "state" / "gait" / "repositories.json"
