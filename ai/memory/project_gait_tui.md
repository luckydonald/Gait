---
name: gait-tui-maintenance
description: "How to maintain Gait's Git replay, editor handoff, and Textual verification flows."
metadata:
  node_type: memory
  type: project
  originSessionId: e7032fd3-3877-42fe-9c7d-1617373fff39
  modified: 2026-11-29T20:47:42.001Z
---

# Gait TUI maintenance

[Plan 005](../plans/005_gait-build-the-tui-application.md) records the implementation decisions and phase gates.
Use the [functional screen notes](../plans/002_gait-tui-screen-mocks.md) for behavior and the [HTML walkthrough](../mocks/tui-mocks.html) for screen IDs, keyboard paths, and final visual choices.

## Replay and editor handoffs

- Keep Git operations in `src/gait/core/` so the TUI and shell commands share one implementation. Gait stores its operation checkpoint and lock in the common Git directory, while editor scratch files live in the active worktree's Git directory. A command run from the main checkout may be continuing a replay in a linked worktree.
- Before rewriting a branch, pin the refs and back up the tip the operation will replace. Rebase backs up its source, while merge and cherry-pick back up their destination. Gait uses the target checkout's `scripts/tag_backup.py` when it exports `create_backup_tag`. The fallback creates `bak/<full SHA>` directly.
- Conflict undo restores the original Git index stages even after staging the file. Test resolver changes with an actual conflict and continue through the next replay step. The shell handoff binds `commit-msg.txt` to the pending commit and tracks its digest so edited drafts cannot carry over to a different step.
- Cross-repository patch replay imports the original base blobs for `git am -3`, which lets Git surface conflicts in independently initialized repos. Exercise both changed and missing target files. A remote destination keeps its result on a local `gait/patch-*` branch for optional push confirmation.
- For `base/base`, use first-parent history to distinguish a direct fork and an earlier merge. A shared root alongside an explicit merge is classified as merged-in. Merge is recommended after a prior merge, and choosing rebase opens the Cancel-default warning. Training `git rerere` from prior merges is deferred.

## Verification

- Run `uv run pytest` and `uv run pyright`. On this Mac, `/opt/homebrew/bin/uv` worked with Python 3.14 when the older `uv` on the shell path did not. `UV_CACHE_DIR=/private/tmp/gait-uv-cache` kept the cache writable in the sandbox.
- Build real Git histories with `tests/fixtures/demo_repo.py` and use disposable local remotes for fetch and pull. Run the live Paseo fixture with daemon access when available. Avoid overlapping live Paseo runs because the fixture archives leftover workspaces with the shared `gait-test-` prefix.
- `pilot.press` can return before Git work started by the key has finished, so on a loaded machine tests must wait for the resulting state. A nearly full disk also fails single snapshot tests with an `OSError`.
- Gait is installed in editable mode here, so the user's running `gait` uses the working tree and writes the real `~/.local/state/gait/repositories.json`.
- Use the Textual pilot for keyboard flows and compare the 100×30 SVG captures with the HTML mocks. Refresh intentional snapshot changes before starting the full verification run, since an already-running suite can compare old code with new baselines. For a coverage audit, map the unparameterized captures to S00, S04, and S25, and account for the extra S07 and no-Paseo captures.
- Use a real PTY and `EDITOR=nano` to verify a terminal editor handoff. The S13 snapshots capture Gait's file preview while the editor itself draws on the suspended terminal. Build the demo, start a rebase, edit one conflicted hunk in Nano, and hand off with `C`. An unresolved `gait continue` exits 1 and reports the file. After resolving it, run `gait continue` again and verify exit 0 and matching `deploy4` and `feature/polls` tips.
