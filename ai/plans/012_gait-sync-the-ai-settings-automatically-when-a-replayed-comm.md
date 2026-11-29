# Gait: sync the AI settings automatically when a replayed commit touches them

**Commit style:** Skill `/commit-with-lplp-style` is active — auto-commit following it for this implementation.

## Task

> Fix @ai/errors/1.md - we need to run `sync_settings.py` automatically, if a settings file got touched.
> Note, this is a `base/base` specific, which we need to handle, but at the same time other users will not have this.
> Follow the general /todo-loop without touching todos, so no sync etc. The text is the todo.
> Note that in the root git of this worktree there's an agent already working with possible local changes, which can be ignored as we'll eventually rebase this branch on top once it's done.

There is no CalDAV todo, so no todo sync, status change or tick, and no `todo:{uuid}` lines.

## Context

The repro is a rebase of `mane` onto `base/base` in `ai-usage`, stopped at commit 12/474 after a conflict in `.codex/rules/generated.rules`.
Gait's `git commit` runs the `ai-settings-sync` pre-commit hook, which fails because the resolved rules file differs from what the sync script renders.
Every `gait continue` fails the same way until the user runs the script and stages its output by hand.
The saved `git status` also shows an unstaged `generated.rules`, which pre-commit stashes away, so a fix that is not staged does not count.

In a throwaway clone, a moved rule line was repaired by one sync run, and `--check` passed afterwards.

## Changes

### New module `src/gait/core/settings_sync.py`

`async def sync_settings(repo: Repository) -> tuple[Path, ...]` returns the paths it staged.

1. Do nothing unless this is a base repository: `refs/remotes/base/base` exists and the checkout contains `scripts/°base/ai/settings/sync.py`.
   That is the file `scripts/sync_settings.py` links to and the one the hook runs.
2. Do nothing unless the commit about to be made touches a file the script manages:
   `ai/settings/settings.json`, `.claude/settings.json`, `.codex/hooks.json`, `.codex/config.toml`, `.codex/rules/generated.rules`, `.github/hooks/generated.json`, `.mcp.json`,
   or anything under `ai/skills/`, `.agents/skills/`, `.claude/skills/`, `.claude/commands/`, `.codex/commands/` (the hook checks the skills too).
3. Run the script with `sys.executable` (it only needs the standard library), using the existing `run_command`.
4. Stage exactly the files the run changed, plus unstaged edits to managed files that are already part of this commit (the repro case).
   Other unstaged or untracked files stay as they are, and the gitignored `.local` outputs are never staged.

A failing script raises, so the operation stays at its checkpoint, shows the output as the last error, and can be continued after a fix.

### Call sites

- `Sequencer.complete_step` in `src/gait/core/sequencer.py`: before `write-tree`, when HEAD is still `step_head`.
  This covers rebase, merge and cherry-pick, clean steps, resolved conflicts and retries of a failed commit.
  The saved `step_tree` includes the synced files, so crash recovery keeps working.
  The stuck `ai-usage` rebase gets through with a plain `gait continue`.
- `continue_adopted` in `src/gait/core/adopt.py`: before `git rebase|merge|cherry-pick|revert --continue` for operations started with Git.

### Reporting

Gait changes commit content here, so it says so, the same way as the prompt log auto-merge.

- `OperationState.settings_synced: dict[str, list[str]]` in `src/gait/core/state.py`, keyed by replayed commit.
- Progress screen row: `settings synced, N files` (`src/gait/ui/screens/progress.py`).
- Result screen: `✓ AI tool settings synced in N commit(s)` (`src/gait/ui/screens/result.py`).
- `gait continue` output: the synced paths on the commit line (`src/gait/output/continue_text.py`).

### Docs

A short paragraph in `CLAUDE.md` describing when Gait runs the sync script.

## Not included

- Patch transfers, because `git am` does not run the pre-commit hook.
- The "commit staged" dialog of the checkout changes screen, where the user composes the commit by hand.

## Tests

New `tests/test_settings_sync.py`, using the demo repository (it already has `base/base`) with a small stand-in sync script and a real `pre-commit` hook running it with `--check`.

- A rebase step with drifted generated settings completes, and the commit holds the synced file.
- The repro: stale staged file plus an unstaged fix after a conflict.
- A merge step and an adopted `git rebase --continue`.
- The script does not run for commits without settings changes, without the script, or without `base/base`.
- Unrelated unstaged and untracked files are not staged.
- A failing script keeps the checkpoint, and a later continue succeeds.
- The continue report names the synced files.

## Verification

- `uv run pytest` and `uv run pyright`.
- In a disposable clone of this repository, replay a commit with a drifted `generated.rules` through Gait with the real script and hook check.

## Delivery

Commits stay on `run-sync-settings-on-settings-change`.
No rebase onto `mane` and no push while the other agent works in the main checkout.
Afterwards fold the `ai:` auto-commits into the work commit, with a backup tag.
