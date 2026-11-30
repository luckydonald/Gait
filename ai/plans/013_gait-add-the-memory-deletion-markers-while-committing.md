# Gait: add the memory deletion markers while committing

**Commit style:** Skill `/commit-with-lplp-style` is active, so the implementation is auto-committed following it.

## Task

> Another special case we should support out-of-the-box, the memory deletion check hook.
> Note down the current state of `ai-usage` and copy over the relevant `.git/.gait/` files as `ai/errors/2.*.*`.

Answers to the planning questions:

- Replay: add the marker silently **only if the original commit deleted the file**, otherwise stop for confirmation.
- Hook call: **add an API to base** and import it, like the settings sync.

## Context

The capture is done, see `ai/errors/2.md`, so `ai-usage` is free to be cleaned up and reused.

A rebase of `mane` onto `base/base` stopped at commit 409/474, `0fe1df6a`, which deletes `ai/memory/2026-07-20-history-master-replay-guards.md`.
The `require-memory-delete-marker` commit-msg hook rejects it, because the old message lacks the `Deleted Memory: <name>` line.
Every `gait continue` fails the same way.

Git runs this hook for `git commit`, and for `merge`, `cherry-pick` and `revert --continue`.
I checked that `git rebase --continue` and `git am` skip it.

## Part A: hook script (this repo and `../base`)

`scripts/°base/git/hooks/commit/require_memory_delete_marker.py` gets a public API, and `main` uses it, so the hook behaves as before.

- `API_VERSION = 1`
- `check_message(root: Path, message: str) -> dict`, which only reads and returns:
  - `missing`: one `{"marker": "Deleted Memory: x.md", "paths": ["ai/memory/x.md"]}` per marker the staged deletions in `root` still need.
  - `message`: the given message with those marker lines appended as the final block.
    An empty line separates it from the text, and it extends a marker block which is already there.

The folders, the marker format and its placement stay defined in this script only.

One `[base] [Gait] git/hooks: ai: Run: …` commit with tests in `scripts/°base/tests/test_memory_delete.py`, cherry-picked onto the `base` branch in `~/Documents/programming/Python/base`.
The uncommitted files there stay untouched.
Nothing is pushed.

## Part B: Gait

### B1. Shared loader

Move `load_library` from `src/gait/core/settings_sync.py` into a new `src/gait/core/base_scripts.py`.
It keeps the unique module name, the `sys.modules` cleanup and `dont_write_bytecode`, and also loads a single script file.

### B2. New `src/gait/core/memory_markers.py`

- Active only if `refs/remotes/base/base` exists and the checkout contains the hook script.
- Checks `API_VERSION`, the function and its signature, and validates the result with pydantic models.
- Catches `Exception` and `SystemExit`.
  A failure becomes a warning, which is only added to the error of a failing commit.
  An outdated script only warns if a deletion is staged.
- `settle_markers(repo, state, sha, message, confirmed) -> (message, markers, warning)`.
- A marker needs no confirmation if all its paths were deleted by the original change, listed with `git diff --no-renames --diff-filter=D`:

  | Operation           | Original change                |
  | ------------------- | ------------------------------ |
  | rebase, cherry-pick | `sha^1` to `sha`               |
  | merge               | `HEAD...source_head`           |
  | revert              | none, so it always asks        |

- Otherwise raise `MemoryReview` with those markers and the staged diff of the files.
  Its digest is stored in `state.memory_review`, and a confirmation only counts while it still matches.
  An accepted digest is kept in `state.memory_confirmed` until the step is committed.

### B3. Replay and adopted operations

- `replay_apply.py`: split the message selection out of `commit_step`, so the markers can be appended to the original or edited message.
- `Sequencer.complete_step`: after `settle_settings`, before `write-tree`.
- `continue_adopted`: for merge, cherry-pick and revert, append the markers to `MERGE_MSG` before `--continue`.
- `state.py`: `memory_review`, `memory_confirmed`, `memory_markers` (per commit, recorded after a successful commit) and `settings_skipped`.
  All are reset like their settings counterparts, also by `restack`.
- Both reviews can hit the same step.
  `settle_settings` therefore remembers a **commit without sync** answer in `settings_skipped`, as otherwise the two dialogs would ask in turns forever.

### B4. UI and shell

- New `src/gait/ui/dialogs/memory_delete.py`: the files, the marker lines and the scrollable diff, in a destructive frame which fits 51×21.
  `a` adds the markers and commits, `esc` cancels.
- `progress.py` and `app.py` (`run_continue_check`) open it like the sync dialog, and `c` retries after cancelling.
- `cli.py`: `gait continue --confirm-memory-deletion`, with the report in `continue_text.py` listing the files, diff and commands.
- Added markers show on the progress row, the result screen and in the `gait continue` output.
- **commit staged…** in `checkout_changes.py`: after the settings step, the message dialog lists the marker lines it will append.
  Submitting that dialog is the confirmation.

### B5. Docs

- `README.md`: a "Memory deletion markers" section below the settings sync.
- `CLAUDE.md`: when Gait calls the hook script, and that `API_VERSION` is raised on both sides.

## Retrying `ai-usage`

The replay checkout runs the script of the destination, so old destinations only get the warning.

1. Push the `base` checkout.
2. Clean up the failed attempt in `ai-usage`, keeping the `scripts/run.sh` change if you want it (`ai/errors/2.unstaged.patch`).
3. Fetch `base`, then start the rebase onto the new `base/base` tip.

## Limits

- Adopted rebases are left alone, as `git rebase --continue` normally skips the hook.
- Patch transfers are left alone, because `git am` doesn't run it.
- The "settings script is too old" line in your error stays as is.
  It showed because the rebase started onto a `base/base` without the sync API.

## Tests and verification

New `tests/test_memory_markers.py` with a fixture which copies the real hook script into the demo repository and installs it as `commit-msg` hook.

- The repro: a replayed deletion without marker gets it and is committed, for rebase, merge and cherry-pick.
- A message which already has the marker stays unchanged, and an edited message keeps its edits.
- A deletion added during conflict resolution stops, and the shell flag and the dialog continue.
  A changed set of deletions asks again.
- Adopted merge, cherry-pick and revert.
- A settings review and a memory review on the same step both finish.
- No run without the script or `base/base`.
  An old or broken script only warns, and leaves no module or `__pycache__` behind.
- The commit staged dialog, with snapshots of both dialogs at 51×21.

Then `uv run pytest`, `uv run pyright`, and the base script tests in both repositories.
Finally replay the real commit `0fe1df6a` with the real hook in a disposable clone of `ai-usage`, leaving the original untouched.

## Delivery

Commit the `ai/errors/2.*` capture on its own, as it is (a scan for tokens and private keys found none).
Commits stay on `clumsy-mouse`, without rebasing or pushing.
Afterwards fold the `ai:` auto-commits into the work commits, with a backup tag.
