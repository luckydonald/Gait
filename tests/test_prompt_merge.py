"""Check prompt append handling and preservation of overlapping edits."""

from pathlib import PurePath

import pytest

from gait.core.prompt_merge import is_prompt_log, merge_prompts


@pytest.mark.parametrize(("path", "expected"), [
    ("ai/prompt.md", True),
    ("ai/query.md", True),
    ("sync_todo/ai/prompt.md", True),
    ("a/b/ai/query.md", True),
    ("ai/prompt.md.bak", False),
    ("xai/prompt.md", False),
    ("ai/sub/prompt.md", False),
    ("prompt.md", False),
])
def test_prompt_logs_are_found_in_subprojects(path: str, expected: bool) -> None:
    assert is_prompt_log(PurePath(path)) is expected


def test_concurrent_appends_preserve_main_then_branch() -> None:
    result = merge_prompts("first\n", "first\nmain note\n", "first\nbranch note\n")
    assert result.text == "first\nmain note\nbranch note\n"
    assert result.conflicts == 0
    assert result.appended_lines == 1


def test_applies_branch_fix_and_preserves_main_change() -> None:
    result = merge_prompts(
        "hello   world\npreserve\nold\nend\n",
        "hello   world\npreserve\nnew\nend\nmain\n",
        "hello world\npreserve\nold\nend\nbranch\n",
    )
    assert result.text == "hello world\npreserve\nnew\nend\nmain\nbranch\n"
    assert result.conflicts == 0


def test_deduplicates_identical_tail_and_composes_boundary_insertion() -> None:
    result = merge_prompts("one\ntwo\n", "insert\none\ntwo\nend\n", "ONE\ntwo\nend\n")
    assert result.text == "insert\nONE\ntwo\nend\n"
    assert result.appended_lines == 0


def test_overlapping_change_gives_diff3_and_preserves_tail() -> None:
    result = merge_prompts(
        "keep\nold\nend\n", "keep\nmain change\nend\nappend main\n",
        "keep\nbranch change\nend\nappend branch\n",
    )
    assert result.conflicts == 1
    assert "<<<<<<< main\nmain change\n||||||| base\nold\n=======\nbranch change\n>>>>>>> branch\n" in result.text
    assert result.text.endswith("end\nappend main\nappend branch\n")
