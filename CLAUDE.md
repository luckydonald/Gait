# CLAUDE.md

Gait is a Python 3.14+ terminal UI and shell CLI for Git operations and conflict resolution. The CLI entry point is `src/gait/cli.py`, and the Textual app starts in `src/gait/ui/app.py`.

## Development

Run `uv run pytest` for the test suite, `uv run pyright` for strict type checking, and `uv run gait .` to try the UI.
UI tests use Textual's Pilot with disposable Git repositories from `tests/fixtures/demo_repo.py`.
`SelectList` rows can wrap, so scroll positions are measured in lines.
`max-height: 1fr` can use the full parent height. Screens use `FittedPane` to reserve room for neighbouring widgets, and dialogs use docking to keep controls visible.
For an intentional UI change, update the affected snapshots with `--snapshot-update` and review the resulting changes under `tests/__snapshots__/`.

The local checkout of `luckydonald/base` is at `~/Documents/programming/Python/base`.

## Main screen navigation

`src/gait/ui/screens/dashboard.py` holds the current drill-down level and loads previews for the visible panes.
The window shows the focused pane and its preview, or the parent pane next to the focused pane at the end of the chain.
`src/gait/ui/widgets/drill_panes.py` renders the details, changed files, and diff panes.
`src/gait/ui/app.py` restores selections when switching layouts and uses the terminal width to decide when to open the full-screen chain.
The drill-down level stays in memory. Each launch starts on the worktrees pane.

Level 0 previews repositories in a worker using the active repository's Paseo overview and separate selection state.
Switching repositories loads a new state store and mounts a fresh dashboard.
`src/gait/core/repositories.py` stores the global history of primary checkouts. The autouse fixture in `tests/conftest.py` sets `XDG_STATE_HOME` to each test's temporary directory.
Set it to a disposable directory before launching Gait from a manual test script, too.

The action menu in `src/gait/ui/dialogs/actions.py` uses the dashboard's selected checkout.
The dashboard handles unavailable actions before delegating to `GaitApp.dashboard_action`. Compact footer labels are determined separately from key availability.

`src/gait/ui/screens/remotes.py` reloads branch tracking when its screen resumes, and reuses the commit, fetch, and pull screens.
`src/gait/core/remotes.py` matches remote refs to the longest configured remote name and strips credentials from displayed fetch URLs.

## AI tool settings sync

- `src/gait/core/settings_sync.py` imports `scripts/°base/ai/settings/°settings_lib/api.py` from the checkout being committed. It only runs if `refs/remotes/base/base` exists, and any failure of the script becomes a warning.
- The script owns the list of settings files and decides what a sync would drop or restore. Don't repeat those rules in Gait. When the signature or report shape of `api.sync` changes, raise `API_VERSION` on both sides.
- `settle_settings` runs before `Sequencer.complete_step` writes the tree and before `continue_adopted`. A lossy result raises `SettingsReview`, and a choice only counts while the report matches the stored digest.
- The library belongs to luckydonald/base. Commit changes to it here and in the base checkout.
- `src/gait/core/memory_markers.py` imports `scripts/°base/git/hooks/commit/require_memory_delete_marker.py` the same way, through the loader in `base_scripts.py`. The script owns the memory folders and the marker format. When the signature or result of `check_message` changes, raise `API_VERSION` on both sides.
- `settle_markers` runs after `settle_settings`, once the index is final. It adds markers for deletions of the original change, and raises `MemoryReview` for any other.
- `src/gait/core/commit_trailers.py` imports `scripts/°base/git/hooks/commit/reject_co_authored_by.py` in the same way. The script owns the trailer names and which lines get removed, with its own `API_VERSION`.
- `review_rejection` raises `TrailerReview` only after a commit failed with the script's rejection text, so a checkout without the hook is never asked. `settle_trailers` applies the answer before `settle_markers`.
- Several reviews can stop the same step, so answers have to survive the other reviews: see `settings_skipped`, `memory_confirmed` and `trailer_confirmed`.

## Cleanup and continuation

- `src/gait/core/cleanup.py` owns the cleanup order and rechecks the refs and worktree before each action. Both the terminal UI and shell command use it.
- `src/gait/ui/screens/cleanup.py` runs cleanup in a Textual worker so it can redraw the shared `⟳` marker while Git or Paseo is running. Automatic cleanup uses the same steps. Dirty-worktree confirmation grants force for the current step only.
- `src/gait/core/state.py` stores data under `.gait/` in Git's common directory, so linked worktrees share it. `ui.json` stores the conflict-mode preference, and `state.json` records the mode chosen for the current operation.
- `src/gait/core/continuation.py` owns the checkpoint and editable `commit-msg.txt` draft. `src/gait/output/continue_text.py` writes the shareable `continue.md` atomically, with absolute paths for files and commands. Clearing the operation also removes the handoff.
