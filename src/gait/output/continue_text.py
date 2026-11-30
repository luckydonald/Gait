"""S17, S18 and S19 console text and colors."""

import json
import shlex
from pathlib import Path
from textwrap import indent

from rich.console import Console
from rich.text import Text

from gait.core.commit_trailers import TrailerReview
from gait.core.continuation import ContinueResult, Unresolved, pending_sha
from gait.core.memory_markers import MemoryReview
from gait.core.replay_worktrees import DestinationMoved
from gait.core.settings_sync import SettingsReview
from gait.core.shorten import shortest_path
from gait.core.state import OperationState, StateStore, atomic_write


def console_output(text: Text, color: str = "auto", *, error: bool = False) -> None:
    options = None if color == "auto" else color == "always"
    console = Console(
        stderr=error, force_terminal=options, no_color=None if color == "auto" else color == "never",
        color_system="standard" if color == "always" else "auto",
    )
    console.print(text, soft_wrap=True, highlight=False)


def describe(state: OperationState) -> str:
    line = f"{state.kind} {state.branch} → {state.destination}"
    sha = pending_sha(state)
    if sha and state.kind != "merge":
        line += f", commit {state.index + 1}/{len(state.commits)} {sha[:8]}"
    return line


def handoff(state: OperationState, paths: tuple[Unresolved, ...], store: StateStore, cwd: Path, *, target: Path | None = None) -> Text:
    text = Text("gait: paused ")
    text.append(describe(state) + ".\n", style="yellow")
    for index, item in enumerate(paths):
        count = f"{item.hunks} {'hunk' if item.hunks == 1 else 'hunks'}" if item.hunks else "unmerged"
        text.append(f"  {'unresolved' if index == 0 else '':<12} {item.path.as_posix():<25} {count}\n", style="red")
    if state.draft_step:
        text.append(f"  commit msg   {shortest_path(store.message_path, cwd)}   (edit to change message/metadata)\n")
    text.append(f"  state        {shortest_path(store.operation_path, cwd)}\n\n")
    argument = f" {shlex.quote(str(target))}" if target else ""
    text.append(f"Fix the files with any tool, then run:   gait continue{argument}\n")
    text.append(f"Back to the interactive resolver:        gait resolve{argument}\n")
    text.append(f"Give up and restore the backup tag:      gait abort{argument}")
    return text


def save_handoff(state: OperationState, paths: tuple[Unresolved, ...], store: StateStore, checkout: Path) -> Text:
    """Write a handoff that can be read and acted on from another directory."""
    sections = ["# Gait continuation", f"Gait paused {describe(state)}."]
    locations = [f"Operation worktree: {state.worktree}", f"State: {store.operation_path}"]
    if state.draft_step:
        locations.append(f"Commit message and metadata draft: {store.message_path}")
    sections.append(indent("\n".join(locations), "    "))
    if paths:
        unresolved: list[str] = []
        for item in paths:
            path = state.worktree / item.path
            location = f"{path}:{item.line}" if item.line is not None else str(path)
            count = f"{item.hunks} {'hunk' if item.hunks == 1 else 'hunks'}" if item.hunks else "unmerged"
            unresolved.append(f"{location}  ({count})")
        sections.extend(["## Unresolved files", indent("\n".join(unresolved), "    "), "Resolve the files above, then continue."])
    target = shlex.quote(str(checkout))
    sections.extend([
        "## Commands",
        f"Continue the operation.\n\n    gait continue {target}",
        f"Open the interactive resolver.\n\n    gait resolve {target}",
        f"Abort the operation.\n\n    gait abort {target}",
    ])
    atomic_write(store.handoff_path, "\n\n".join(sections) + "\n")
    return Text(f"gait: Markdown handoff saved to {store.handoff_path}")


def unresolved_rows(items: tuple[Unresolved, ...]) -> Text:
    text = Text("gait: still unresolved:\n", style="red")
    for item in items:
        where = f"{item.path}:{item.line}" if item.line is not None else str(item.path)
        detail = f"conflict markers present ({item.marker})" if item.marker else "unmerged in Git index"
        text.append(f"  {where}  {detail}\n")
    return text


def continuation_report(result: ContinueResult) -> Text:
    text = Text()
    before, after = result.before, result.after
    if before.destination_head != after.destination_head:
        text.append(f"gait: replayed onto the new {after.destination} tip {after.destination_head[:8]}.\n", style="blue")
    for index, sha in enumerate(after.commits):
        if sha in before.replayed or sha not in after.replayed:
            continue
        word = "resolved and committed" if sha in after.manual_conflicts else "committed"
        line = f"gait: commit {index + 1}/{len(after.commits)} {sha[:8]} {word} as {after.replayed[sha][:8]}."
        if notes := after.prompt_notes.get(sha):
            line += " " + ", ".join(f"{path} auto-merged" for path in notes) + "."
        if synced := after.settings_synced.get(sha):
            line += f" Settings synced: {', '.join(synced)}."
        if markers := after.memory_markers.get(sha):
            line += f" Added to the message: {', '.join(markers)}."
        if removed := after.trailers_removed.get(sha):
            line += f" Removed from the message: {', '.join(removed)}."
        text.append(line + "\n", style="green")
    # Operations started with Git don't record their replayed commits.
    for sha, synced in after.settings_synced.items():
        if sha not in after.replayed and synced != before.settings_synced.get(sha):
            text.append(f"gait: settings synced: {', '.join(synced)}.\n", style="green")
    for sha, markers in after.memory_markers.items():
        if sha not in after.replayed and markers != before.memory_markers.get(sha):
            text.append(f"gait: added to the message: {', '.join(markers)}.\n", style="green")
    for sha, removed in after.trailers_removed.items():
        if sha not in after.replayed and removed != before.trailers_removed.get(sha):
            text.append(f"gait: removed from the message: {', '.join(removed)}.\n", style="green")
    if result.unresolved:
        description = describe(after)
        if pending_sha(before) == pending_sha(after) and result.subject:
            description += " " + json.dumps(result.subject, ensure_ascii=False)
        text.append(f"gait: {description}.\n")
        text.append_text(unresolved_rows(result.unresolved))
        text.append("gait: fix and run `gait continue` again.")
    else:
        if after.destination_moved and not before.destination_moved:
            text.append(f"gait: fast-forwarded {after.destination} {after.destination_head[:7]} → {after.result_head[:7]}.\n", style="blue")
        if stash := after.autostash:
            text.append(f"gait: {stash.notice}\n", style="yellow" if stash.warning else "green")
        text.append(
            f"gait: done. Run `gait cleanup {after.branch}` or `gait` for the interactive cleanup.",
            style="green",
        )
    return text


def destination_moved_report(error: DestinationMoved, path: Path) -> Text:
    argument = f" {shlex.quote(str(path))}" if path != Path.cwd() else ""
    text = Text(f"gait: {error}\n", style="yellow")
    text.append(f"  gait continue --restack{argument}    replay the resolved commits onto the new tip\n")
    text.append(f"  gait abort{argument}                 restore the original branch")
    return text


def append_diff(text: Text, diff: str) -> None:
    for line in diff.splitlines():
        style = "green" if line.startswith("+") else "red" if line.startswith("-") else ""
        text.append(line + "\n", style=style)


def memory_review_report(review: MemoryReview, path: Path) -> Text:
    argument = f" {shlex.quote(str(path))}" if path != Path.cwd() else ""
    text = Text("gait: this commit deletes memory files which the original change kept.\n", style="yellow")
    for item in review.markers:
        text.append(f"  {item.marker}\n")
        for deleted in item.paths:
            text.append(f"    {deleted}\n")
    text.append("\n")
    append_diff(text, review.diff)
    text.append(f"\n  gait continue --confirm-memory-deletion{argument}    add the markers and commit\n")
    text.append(f"  gait abort{argument}                                 restore the original branch")
    return text


def trailer_review_report(review: TrailerReview, path: Path) -> Text:
    argument = f" {shlex.quote(str(path))}" if path != Path.cwd() else ""
    text = Text("gait: the commit message hook rejects some lines of this message.\n", style="yellow")
    for line in review.removed:
        text.append(f"  - {line}\n", style="red")
    text.append("\nThe message without them:\n")
    text.append(indent(review.message.rstrip("\n"), "  ") + "\n\n")
    text.append(f"  gait continue --remove-trailers{argument}        remove them and commit\n")
    if review.more:
        text.append(f"  gait continue --remove-all-trailers{argument}    also remove them from all further commits\n")
    text.append(f"  gait abort{argument}                            restore the original branch")
    return text


def settings_review_report(review: SettingsReview, path: Path) -> Text:
    argument = f" {shlex.quote(str(path))}" if path != Path.cwd() else ""
    text = Text("gait: syncing the AI tool settings would drop or restore entries.\n", style="yellow")
    text.append(indent(review.report.losses(), "  ") + "\n\n")
    for file in review.report.files:
        append_diff(text, file.diff)
    text.append(f"\n  gait continue --sync-settings{argument}         apply this sync and commit\n")
    text.append(f"  gait continue --skip-settings-sync{argument}    commit without it\n")
    text.append(f"  gait abort{argument}                            restore the original branch")
    return text


def status_report(state: OperationState | None, paths: tuple[Unresolved, ...]) -> Text:
    if state is None:
        return Text("gait: no saved operation.")
    text = Text(f"gait: {describe(state)}. {state.phase}.")
    if paths:
        text.append("\n")
        text.append_text(unresolved_rows(paths))
        text.rstrip()
    return text


def no_terminal(state: OperationState | None) -> Text:
    text = Text("gait: error: no TTY, the interactive UI can't start.", style="red")
    if state is None or state.phase == "completed":
        return text
    text.append(f"\ngait: resumable {describe(state)}.\ngait: use one of:\n", style="not bold default")
    text.append("  gait continue    check the files and continue\n", style="default")
    action = "abort the operation" if not state.backup else f"restore {state.backup} and drop the operation"
    text.append(f"  gait abort       {action}\n  gait status      show the current state", style="default")
    return text
