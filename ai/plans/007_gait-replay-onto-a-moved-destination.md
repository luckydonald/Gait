# Gait: replay onto a moved destination, refresh the commit message draft

**Commit style:** Skill `/commit-with-lplp-style` is active — auto-commit following it for this implementation.

## Context

Both problems showed up while finishing a rebase of `DockerTgBot` with `gait continue`.

1. Two hook commits landed on `deploy4` during a conflict pause.
   `gait continue` then failed with `deploy4 changed since Gait started`, every retry failed the same way, and `gait abort` was the only way out, which throws the resolutions away.
   `Sequencer.finish` had already moved the feature branch before `fast_forward` raised.
2. After the CLI `gait continue` stopped at commit 2, `.git/.gait/commit-msg.txt` still held commit 1's draft with `draft_step` pointing at commit 1, so edits for commit 2 would have been ignored.
   Only the TUI calls `prepare_handoff`.

All paths below are in `/Users/user/Documents/programming/Python/Gait` (branch `mane`).

## Fix 1: commit message draft after a CLI stop

- `src/gait/cli.py::command`: after `continue_operation`, if `result.after.phase == "conflict"` and `result.after.draft_step != pending_sha(result.after)`, call `core/continuation.py::prepare_handoff`.
- Only for a new step.
  On the same step the draft keeps the user's edits, and `pause_files` must stay as recorded, since `retry_prompts` would otherwise re-merge over a half edited prompt log.
- Only in the CLI, not inside `continue_operation`.
  The TUI keeps message edits in `state.edits`, and a pre-written draft would go stale next to them.
- Tests in `tests/test_continue.py`: stop at a second conflicting commit through the CLI, check that the draft names the new commit, edit it, continue, check the resulting subject and author.
  A second unresolved `gait continue` on one step keeps the edited draft and `pause_files`.

## Fix 2: offer to replay onto the new destination tip

Applies to `rebase` with `fast_forward_destination`.

### Detect (`core/sequencer.py`, `core/replay_worktrees.py`)

- Check the destination at the start of `finish`, before the backup tag and before any ref moves.
- Destination equals `destination_head` or `result_head`: unchanged behavior.
- Destination already contains `result_head`: complete without moving it.
- Destination moved forward (`destination_head` is its ancestor): raise `DestinationMoved(OperationError)`, next to `DirtyCheckout`, carrying both tips and the count of new commits.
  Keep the words `changed since Gait started` in the message.
- Destination rewritten: refuse as today and point to `gait abort`.
- `fast_forward` keeps its guard for a move between the check and the merge.

### Replay: new `Sequencer.restack()`

Under the operation lock, only in phase `finishing`, only for a forward move:

1. Require a clean replay checkout whose `HEAD` is `result_head`, or already the new tip (a rerun after a crash).
2. Tag `result_head` with `core/backup.py::create_backup_tag`, so the resolved commits stay reachable.
3. If `checkout_ref` already points at `result_head` (a state left by the old code), move it back to `source_head` with `move_ref`.
4. `git switch --detach <new tip>` in the replay checkout.
5. Save the state: `commits` becomes the replayed commits in order, `edits` is re-keyed to them, `destination_head` the new tip, `index = 0`, `replayed` and `result_head` and `draft_step` empty, phase `ready`.

`source_head` and `backup` stay, so `gait abort` still restores the original branch.
`prompt_notes` and `manual_conflicts` stay for the summary.
The normal `advance` then does the replay, including conflicts and the prompt log auto-merge.

### CLI

- `gait continue --restack`: `restack()`, then the usual continue.
  Any other action with `--restack` is a parser error, and without a moved destination it says that there is nothing to replay.
- Plain `gait continue` on `DestinationMoved` exits 1 and prints (rendered in `output/continue_text.py`) the move, `gait continue --restack` and `gait abort`.
- `continuation_report` says that it replayed onto the new tip when `destination_head` differs between `before` and `after`.

### TUI

- `ui/screens/progress.py`: catch `DestinationMoved` and open `ConfirmDialog` ("Destination moved", action "Replay").
  Accept calls `restack()` and replaces the screen through `GaitApp.show_progress`, which loads the new commit rows.
  Cancel leaves the reason visible with `c) retry`.
- `ui/app.py::run_continue_check`: on `DestinationMoved` go to the progress screen, so the dialog lives in one place.

### Tests and docs

- `tests/test_sequencer.py`: moved destination restacks and fast-forwards with the resolutions kept; a conflict during the replay; abort after a restack; the old stuck state (branch already moved); destination already containing the result; rewritten destination; edited author survives.
  Extend `test_failed_fast_forward_does_not_overwrite_other_changes`, its expectations stay true.
- CLI output and exit code in `tests/test_continue.py`, dialog flow in `tests/test_operations_ui.py` with a snapshot.
- `README.md` (short paragraph) and `CHANGELOG.md`.

## Out of scope

Merge and cherry-pick onto a moved destination, and replaying onto a rewritten destination.

## Implementation: Codex does it

1. Move this plan to `Gait/ai/plans/007_gait-replay-onto-a-moved-destination.md` and commit it there as `[gait] replay: ai: Plan: …`.
2. Activate `/commit-with-lplp-style` in this session.
3. Start one Codex agent through `/paseo` (thinking `medium`) with the Gait checkout as its directory, prompted with `/goal implement ai/plans/007_….md`.
   It follows `/commit-with-lplp-style` (`ai/skills/commit-with-lplp-style`) and the code-style guides, makes one commit per fix (`[gait] <area>: ai: Run: …`, Fix 1 first), does not push, and leaves `.env` files alone.
4. I review the diff and rerun the verification, small things I fix myself as their own commit, bigger ones go back to Codex.
5. Run `/move-ai-to-project` for the plan and prompt copies the hooks saved under `DockerTgBot/sync_todo/ai/`.

## Verification

- `uv run pytest` and `uv run pyright` in the Gait checkout; broken tests get fixed in their own commit.
- End to end in a throwaway repo in the scratchpad (`uv run python -m tests.fixtures.demo_repo <dir>`): start a rebase, add a commit to `deploy4` during the conflict, resolve, check the new message of `gait continue`, then `gait continue --restack`, and check that `deploy4` holds both commits.
- Gait is installed editable from that checkout, so the fix is live for `gait` without a reinstall.
- Not covered by an automated run: the dialog in a real terminal.
