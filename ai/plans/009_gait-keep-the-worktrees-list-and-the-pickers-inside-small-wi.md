# Gait: keep the worktrees list and the pickers inside small windows

**Commit style:** Skill `/commit-with-lplp-style` is active — auto-commit following it for this implementation.

## Task

> Check that other screen, too.

Follow-up to plan 008 (commit `7d04d1a`), which fixed the setup screen.
The check found the same kind of bug on the worktrees screen and in some pop-up pickers, and the answer to the offer to fix them was `continue`.
There is no CalDAV todo, so no todo sync, status change or tick.
Codex implements the plan (`/loop-todo-codex`); intel, review, commit and rebase stay with Claude.

All paths are in `/Users/user/Documents/programming/Python/Gait` (branch `mane`).

## Findings

Cause: a list with `max-height: 1fr` may grow as tall as its whole parent, ignoring the widgets above and below it.
The parent then clips the list or its neighbours, and the list thinks all of its lines are visible.

Reproduced with throwaway Pilot scripts on disposable repositories, paseo disabled:

| View | Condition | Result |
|---|---|---|
| Worktrees | 22 worktrees, 100×20 and 100×12 | After `End` the selected row is off screen; details never show. |
| Worktrees | 22 worktrees, 100×30 | Only the first line of the details shows. |
| Worktrees | 5 worktrees, 100×12 | Details and the paseo notice are cut off. |
| `PathPicker` | 20 directories, 100×30, ×20, ×12 | The selected directory goes off screen; the message line never shows. |
| `CherryDialog` | 30 commits at any size, or 4 commits at 100×12 | The error message line never shows. |
| `ResumeDialog` | 100×12 | The header pushes the choices out, with 12 changed files all four of them. |
| `BaseDirectionDialog` | by layout, not reproduced | Same order as `ResumeDialog`; fine at 100×12, expected to fail below. |
| `PickerDialog`, `HunkPicker` | list is the first widget | The selection stays visible. |

## Changes

### 1. Screens: one shared pane which fits its list

- New `src/gait/ui/widgets/fitted_pane.py`: a `Vertical` which limits one `SelectList` child to the pane height minus its other displayed children (height plus margins), at least 3 lines.
  It refits after a resize and on request, always after the layout refresh, and does nothing while its screen is torn down or not current.
- `src/gait/ui/screens/setup.py`: replace `SetupControls` and `OperationSetup.fit_choices` with it, keeping the id `setup-controls`.
- `src/gait/ui/screens/worktrees.py`: wrap the contents in the pane, and refit after the rows are set and after `update_details`, since the details change height with the selection.
- `src/gait/ui/gait.tcss`: remove `max-height: 1fr` from `#worktree-rows`.
- The details and the notice stay directly below the list, as now.

### 2. Dialogs: dock the other widgets (CSS only)

The dialog frames have an automatic height, so docking does not change how they look while there is room.
This was tried with throwaway CSS at 100×30, ×20 and ×12.

- `PathPicker`: dock the path input to the top and `#path-message` to the bottom; the list gets `max-height: 100%`.
- `CherryDialog`: dock `#cherry-message` to the bottom; the list gets `max-height: 100%`.
- `ResumeDialog` and `BaseDirectionDialog`: dock the list to the bottom with `max-height: 100%`, so a small window cuts the header instead of the choices.
- Scope every rule to its dialog class. `PickerDialog` and `HunkPicker` stay as they are.

## Tests

New `tests/test_small_windows_ui.py`, using disposable repositories.
Check visibility by intersecting widget regions with their parent, not by searching the screenshot, since the screen behind a dialog shows through.

- Worktrees with many rows at 100×30, ×20 and ×12: the selected row is on screen after `End` and `Home`, and the details are visible.
- Worktrees with few rows at 100×12: details and notice are visible.
- Worktrees resized from large to small: the selection stays on screen.
- `PathPicker` with 20 directories: the selected row and the message are visible at all three sizes.
- `CherryDialog` with many commits: the selected row and an error message are visible.
- `ResumeDialog` at 100×12 with 12 changed files, and `BaseDirectionDialog` at 100×10: every selected choice is visible.
- The setup tests from plan 008 and all existing snapshots pass unchanged, without `--snapshot-update`.

## Docs

- `CLAUDE.md`: one or two lines. `max-height: 1fr` takes the whole parent; screens use the fitting pane, dialogs dock the other widgets.
- No `README.md` change, and no new strings.

## Verification

- `uv run pytest`
- `uv run pyright`
- Throwaway Pilot renders of the reproduced cases.

## Out of scope

- At 60 columns the worktrees rows wrap below misaligned column headers.
- The preview in `HunkPicker` can be cut off in small windows.
