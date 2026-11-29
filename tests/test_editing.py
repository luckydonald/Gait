"""Editor configuration and lossless message and excerpt round trips."""

from pathlib import Path

import pytest

from gait.core.editing.commit_msg import message_defaults, parse_message, render_message
from gait.core.editing.editor import resolve_editor
from gait.core.editing.excerpt import Excerpt
from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.state import CommitEdit
from tests.fixtures.demo_repo import DemoRepo


def test_commit_message_round_trip_preserves_user_lines() -> None:
    edit = CommitEdit(
        message="%% literal %%\n\n# part of the message\n\n", author_name="Some | Author", author_email="author@example.net",
        author_date="2026-06-15 09:12 +0100", committer_name="Committer", committer_email="person@example.net",
        committer_date="2026-06-15 09:15 +0100",
    )
    text = render_message(edit, ("Rebasing commit №1", "from branch 'topic' onto 'main'"))
    assert parse_message(text) == edit
    with pytest.raises(OperationError, match="six fields"):
        parse_message(text.replace("| Author Name | `Some | Author` |\n", ""))


async def test_editor_precedence_and_git_defaults(isolated_demo: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = await Repository.open(isolated_demo.main)
    await repo.git.run("config", "gait.editor.command", "/usr/bin/true %f")
    await repo.git.run("config", "gait.editor.kind", "detached")
    for key in ("VISUAL", "EDITOR"):
        monkeypatch.delenv(key, raising=False)
    assert (await resolve_editor(repo)).command(repo.root) == ["/usr/bin/true", str(repo.root)]
    monkeypatch.setenv("EDITOR", "/usr/bin/nano")
    monkeypatch.setenv("VISUAL", "/usr/bin/vim")
    editor = await resolve_editor(repo)
    assert editor.name == "vim" and editor.kind == "detached"
    defaults = await message_defaults(repo, isolated_demo.main_tip)
    commit = (await repo.log(limit=1))[0]
    assert defaults.author_name == commit.author
    assert defaults.message == commit.subject


def test_excerpt_mirrors_and_preserves_lines_outside_range(tmp_path: Path) -> None:
    file = tmp_path / "module.py"
    original = "".join(f"line {index}\n" for index in range(40))
    file.write_text(original, encoding="utf-8")
    excerpt = Excerpt.open(file, Path("module.py"), (15, 16), (tmp_path / "first", tmp_path / "second"))
    try:
        assert excerpt.start == 5 and excerpt.end == 26
        assert len(excerpt.scratch.links) == 2
        excerpt.scratch.path.write_text(excerpt.previous.replace("line 15\n", "edited\n"), encoding="utf-8")
        assert excerpt.sync()
        assert file.read_text(encoding="utf-8") == original.replace("line 15\n", "edited\n")
        excerpt.discard()
        assert file.read_text(encoding="utf-8") == original
        assert all(not link.is_symlink() for link in excerpt.scratch.links)
    finally:
        excerpt.scratch.close()


def test_excerpt_refreshes_from_worktree_without_losing_external_changes(tmp_path: Path) -> None:
    file = tmp_path / "module.py"
    file.write_text("first\nsecond\n", encoding="utf-8")
    excerpt = Excerpt.open(file, Path("module.py"), (1, 2), ())
    try:
        file.write_text("external\nsecond\n", encoding="utf-8")
        assert excerpt.sync() and "external" in excerpt.previous
        excerpt.scratch.path.write_text(excerpt.previous.replace("second", "editor"), encoding="utf-8")
        assert excerpt.sync()
        excerpt.discard()
        assert file.read_text(encoding="utf-8") == "external\nsecond\n"
    finally:
        excerpt.scratch.close()
