# Gait: scroll the setup screen to the start button on small windows

**Commit style:** Skill `/commit-with-lplp-style` is active — auto-commit following it for this implementation.

## Task

> On the `Rebase + fast-forward` screen the split `Branch to merge`, the continue button is not scrolled to (window height: 20 lines)

There is no CalDAV todo for this, so no todo sync, status change or tick.
Codex implements the plan (`/loop-todo-codex`); intel, review, commit and rebase stay with Claude.

All paths are in `/Users/user/Documents/programming/Python/Gait` (branch `mane`).

## Findings

"Continue button" is `➤ Start rebase`, the selected row in the left pane of `OperationSetup` (`src/gait/ui/screens/setup.py`).
Reproduced with throwaway Pilot scripts on the demo repository, with the feature branch renamed to a long name:

| Window | Result |
|---|---|
| 60×20 | The list shows 12 of 13 lines, `scroll_y` stays 0, `Start rebase` is hidden. |
| 100×12 | The list is taller than its pane, gets clipped, and cannot scroll. `Start rebase` is hidden. |
| 100×20, short names | Everything fits. |

Two causes:

1. `SelectList.reveal_selection` (`src/gait/ui/widgets/select_list.py`) uses the row index as the line number.
   Row labels wrap in narrow panes (Textual ignores the Rich `no_wrap` flag here), so later rows sit further down.
   `Start rebase` is row 6, which is "visible" in a 12 line viewport, while it really is on line 13.
2. `#setup-choices` in `src/gait/ui/gait.tcss` has `height: auto; max-height: 12`, which ignores the space the pane has.
   On short windows the pane clips the list, and the list still thinks all of its lines are visible.

## Changes

### 1. Reveal the selection by line, not by row

In `src/gait/ui/widgets/select_list.py`:

- Build the text of one row (the `" • "` / `"   "` prefix plus the label) in one helper, used by `redraw` and by the measuring.
- `reveal_selection` measures the selected row's first line and its height at the current width of the content `Static`.
  Use Textual's own wrapping for that (`textual.visual.visualize(...)` and `Visual.get_height`, Textual 8.2.8), so it cannot disagree with the rendering.
- Scroll up when the row starts above the viewport, and down when it ends below it.
  A row taller than the viewport shows its first line.
- Do nothing while the widget has no size yet.
- The width changes when the scrollbar appears, so check that the reveal runs after that layout pass.

Rows keep wrapping, so long branch names and the conflict mode line stay readable.
This also fixes the same scroll error in every other `SelectList` (dashboard, pickers, previews).

### 2. Keep the setup list inside its pane

- `OperationSetup` limits the list's `max_height` to the pane height minus the heading and the warning, at least 3 lines.
- Recalculate after `update_preview` and whenever the pane is resized, after the layout refresh.
- Remove the fixed `max-height: 12` from `#setup-choices`.
- The warning stays directly below the list, as in mock S03.

A pure CSS version does not work: `max-height: 1fr` resolves to the full pane height here.
Docking the warning to the bottom works, but moves it away from the list, so it is not used.

## Tests

- `tests/test_operations_ui.py`, parametrized over 60×20 and 100×12, with a long feature branch name:
  - After opening the setup screen, the rendered list contains `➤ Start rebase`.
  - After moving up to the first row and back down, both selected rows are visible each time.
  - With running agents or an error warning, the start row and the warning are both visible where the window has room for them.
- A resize from a large to a small window keeps the start row visible.
- A focused `SelectList` test with wrapping rows: a selected row below the first screen scrolls into view, and moving back up scrolls back.
- Existing snapshots at 100×30 must pass unchanged, without `--snapshot-update`.

## Docs

- Add one short line to the project `CLAUDE.md`: `SelectList` rows can wrap, so scroll positions are lines, not row indexes.
- No `README.md` change, and no new strings.

## Verification

- `uv run pytest`
- `uv run pyright`
- A throwaway Pilot render at 60×20 and 100×12 shows the start button.

## Out of scope

- `#worktree-rows` also uses `max-height: 1fr` above a details widget and may clip it in the same way. Not reproduced, only reported.
