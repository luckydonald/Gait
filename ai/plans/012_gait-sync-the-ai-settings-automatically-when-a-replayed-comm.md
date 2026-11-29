# Gait: sync the AI settings automatically when a replayed commit touches them

**Commit style:** Skill `/commit-with-lplp-style` is active — auto-commit following it for this implementation.

## Task

> Fix @ai/errors/1.md - we need to run `sync_settings.py` automatically, if a settings file got touched.
> Note, this is a `base/base` specific, which we need to handle, but at the same time other users will not have this.
> Follow the general /todo-loop without touching todos, so no sync etc. The text is the todo.
> Note that in the root git of this worktree there's an agent already working with possible local changes, which can be ignored as we'll eventually rebase this branch on top once it's done.

Changes requested on the first plan version:

> - can we import the file detection from the script? I don't wanna hardcode a duplicate here.
> - maybe running the hook as a import + python function call could allow us to better process the results?
>   - if we need to adapt the sync script's code to better plug into it, you can do that, duplicating the commits to the `../base` repository with `[base] [Gait] …: …` commit attribution.
> - obviously all imports must be properly guarded for expected files or functions or parameter or values missing, and the call would also always be in a broad try-except block to not kill our program run.
> - _The "commit staged" dialog of the checkout changes screen, where the user composes the commit by hand._: We kinda should detect and handle that issue there, too, allowing to try to resolve it by running the sync (the dry run diff can be in that confirmation dialog for inspection). As sometimes that script removes the changes instead of duplicating them into the files. It detects the newest file by using git commit change time, and a local change which is not commited yet is (often (?)) not handled properly.
> - Add to the readme that we're compatible to the base repo (github link).

Answers to the planning questions:

- Replay sync: **Ask only if lossy**. Pure additions and reorderings are applied and staged automatically, otherwise Gait stops and shows the diff.
- Sync bug: **Fix it too**. Files with uncommitted changes win, otherwise the newest git commit time decides, including against `settings.json`.

There is no CalDAV todo, so no todo sync, status change or tick, and no `todo:{uuid}` lines.

## Context

The repro is a rebase of `mane` onto `base/base` in `ai-usage`, stopped after a conflict in `.codex/rules/generated.rules`.
Gait's `git commit` runs the `ai-settings-sync` pre-commit hook, which fails on the unsynced rules file at every `gait continue`.
The saved `git status` also shows an unstaged `generated.rules`, which pre-commit stashes away, so a fix that is not staged does not count.

The script currently ranks files by filesystem mtime (`st_mtime`), not by git commit time.
It also merges the native files on top of `ai/settings/settings.json` regardless of age, so edits there to hooks, plugins, MCP servers or skill overrides get reverted.

## Part A: sync script (this repo and `../base`)

All paths below are in `scripts/°base/ai/settings/°settings_lib/`.

### A1. Importable API

- `paths.py`: `MANAGED_FILES` and `MANAGED_DIRS`, built from the existing path constants. This is the only list of settings files.
- `cli.py`: move the layer and skill sync out of `main` into `sync_layers(apply, backup_timestamp)`, which `main` and the API both call. CLI behaviour stays the same.
- `json_io.py`: keep the new text of every recorded change next to `CHANGE_DIFFS`.
- New `api.py` with `API_VERSION = 1` and `sync(root: Path, *, apply: bool) -> dict`.
  - Returns an empty report without syncing, unless the staged changes touch a managed path.
  - Runs inside `contextlib.chdir(root)` with stdout captured, never prompts, and skips the `~/.codex/config.toml` migration.
  - The files in the report are those the sync changes, plus managed files of this commit with unstaged edits (the repro).
  - Each file has `path`, `diff` (index to result), `committed` (false for gitignored files), `removed` and `restored`.
  - `removed`: entries in the index or worktree that the result lacks, including a real file or directory replaced by a symlink.
  - `restored`: entries the pending commit removes that the result brings back.
  - Entries are JSON values for JSON files and lines otherwise, so reordering, deduplicating and the generated count comments do not count.
  - With `apply=True` it writes the files and stages the committed ones. Unrelated and gitignored files are never staged.

### A2. Precedence fix

- New `recency.py`: a file with uncommitted changes ranks `(1, mtime)`, a clean tracked file ranks `(0, last commit time)`.
  Gitignored files and directories outside git rank by mtime like uncommitted ones.
- `settings.json` takes part in the ranking. Native files older than it only add entries, newer ones override its values. A tie goes to `settings.json`.
- The same rule applies to the MCP servers parsed from `.mcp.json` and `.codex/config.toml`, and to the choice among non-canonical skill sources.
- Permission order and the union of permissions stay as they are.
  A removed permission can therefore still come back from another file, which `restored` reports.

### Commits

Two commits, `[base] [Gait] ai/settings: ai: Run: …` (A1 and A2), made here and cherry-picked onto the `base` branch in `~/Documents/programming/Python/base`.
Tests go into `scripts/°base/tests/test_ai_settings_sync.py` and run in both repositories. Nothing is pushed.

## Part B: Gait

### B1. Guarded loader, `src/gait/core/settings_sync.py`

- Active only if `refs/remotes/base/base` exists and the checkout contains `°settings_lib/api.py`.
- Imports the library from that checkout under a unique module name and removes it from `sys.modules` afterwards, because the script differs between repositories and replayed commits.
  `sys.dont_write_bytecode` is set meanwhile, so no `__pycache__` dirties the checkout.
- Checks the function, its signature and `API_VERSION`, and validates the returned value with pydantic models.
- Catches `Exception` and `SystemExit` around import and call. A failure becomes a warning and the commit goes ahead.
  The warning is added to the error if the commit then fails.

The call runs in Gait's process and is synchronous, because the working directory is process-wide.

### B2. Replay

- `Sequencer.complete_step` (rebase, merge, cherry-pick) calls it before `write-tree`, while HEAD is still `step_head`.
- `continue_adopted` calls it before `git … --continue`.
- A dry run comes first. Without `removed` or `restored` entries the sync is applied and staged.
- Otherwise the operation stops at its checkpoint and stores a digest of the report.
  - Progress screen: the sync dialog (B3). `c` retries after cancelling.
  - Shell: `gait continue` prints the entries and the diff. `gait continue --sync-settings` applies, `gait continue --skip-settings-sync` commits as is.
  - A choice only counts while the report still matches the stored digest.
- Synced files are shown on the progress row, the result screen and in the `gait continue` output.

### B3. Sync dialog and the "commit staged" dialog

- New `src/gait/ui/dialogs/settings_sync.py`: the dropped and restored entries, then the scrollable dry-run diff, with docked controls that fit 51×21.
  `a` apply sync, `s` commit without sync, `esc` cancel.
- `CheckoutChanges.action_commit`: if the dry run would change anything, open this dialog before the message dialog, also for lossless changes.
  Applying syncs, stages, refreshes the list and continues to the commit message.

### B4. Docs

- `README.md`: a section stating that Gait is compatible with [luckydonald/base](https://github.com/luckydonald/base): `base/base` updates, prompt log merging and the settings sync.
- `CLAUDE.md`: when Gait calls the sync and where the API lives.

## Limits

- Checkouts with an older script without `api.py` are left to the hook.
  That includes the stopped `ai-usage` rebase, until its `base/base` contains part A.
- Patch transfers are unaffected, because `git am` does not run the pre-commit hook.

## Tests and verification

`tests/test_settings_sync.py` copies the real script library into the demo repository and installs a `pre-commit` hook running `sync.py --check`.

- Lossless drift in a rebase, a merge and an adopted rebase gets synced and committed.
- The repro with a stale staged file and an unstaged fix.
- Lossy drift stops, and both shell flags and the dialog work. A changed report asks again.
- No run without settings changes, `base/base` or the API.
- A broken, old or raising library only warns, and leaves no module or `__pycache__` behind.
- Unrelated files stay unstaged.
- The commit staged dialog flow, with a snapshot of the sync dialog.

Then `uv run pytest`, `uv run pyright`, the base script tests in both repositories,
and a replay with the real hook in a disposable clone of this repository.

## Delivery

Commits stay on `run-sync-settings-on-settings-change`.
No rebase onto `mane` and no push while the other agent works in the main checkout.
Afterwards fold the `ai:` auto-commits into the work commits, with a backup tag.
