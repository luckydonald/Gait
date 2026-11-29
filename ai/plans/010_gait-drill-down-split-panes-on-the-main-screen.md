# Gait: drill-down split panes on the main screen

**Commit style:** Skill `/commit-with-lplp-style` is active — auto-commit following it for this implementation.

## Task

> Have the initial split pane concept more deeply.
> Yeah, i'll try to explain it differenentls:
> The initial screen is the worktrees and the commits there of.
> Upon start, the worktree list pane is selected.
> Now, left shall select the commit list (as before),
> but move that pane to the left split, and have the next view normally reached with enter be the right split.
> This means, the right arrow would move through split panes vertically, a bit like cover flow, what previously enter did, and left does the same as esc did:
> 1.  worktrees / workspaces
> 2. Recent commits on {branch}
> 3. Commit details
> 4. Changed files (tree)
> 5. File diff display
>
> A bit like the macOS folder drilldown thingo, which also ends with the file right-most.
> Now enter usually opens the (former) full screen view, where another enter or escape would continue as before.
> F11 toggles between that "full screen" view and the split pane view.
> On very narrow-width screens, it could be going single-screen mode automatically. The breakpoint for that has yet to be decided. Possibly < 40 columns, the main screen looks usable enough on my phone which gives it 51 columns (and 21 rows with the keyboard extended).
>
> Follow /loop-todo-codex but don't do any todo sync/mcp stuff, as _this message_ is the todo.
>
> Second commit:
> The same to the left from the main menu, however I currently forgot what view I wanted to put there. Gimme some recommendations.
>
> Bonus commit: rename all `↑↓) move` to `↑↓) navigate`, analog for any `←→) move`.

Answers to the planning questions:

- Left view: "Do **1. Repositories**, but implement the **2. Action menu** as overlay, as it would indeed be quite useful on mobile. Numbers 1-6 are quick hotkeys to the list elements, next to the existing hotkeys (e.g. `r) rebase+ff`). A `o) remotes` menu for keeping **4. Remotes** idea around makes sense, too, but it would not be that cover flow, but a separate fullscreen navigation (so as usual `esc` brings you back)."
- Breakpoint: below 40 columns.
- F11: "F11 only, you can still usually use Enter/Esc to go into detail or back to the splits."

Changes requested on the first plan version:

> - Use `←→) navigate panes` and `F11) single pane view`.
> - _The files list keeps a • marker without the blue background while level 5 is focused, so the shown file stays recognizable. Text panes mark focus on their heading._: Ah yes, clearly communicate pane focus by changing the highlight color of an inactive pane (gray), and have the current blue selection on the focused pane only.
> - the focused pane is usually rendered as the left one, unless we can't drill down further.
> - the too-small-phone mode would pretty much be the pre-existing "full screen" variants.

There is no CalDAV todo, so no todo sync, status change or tick.
All paths are in `/Users/user/Documents/programming/Python/Gait` (branch `mane`).

## Context

The dashboard (`src/gait/ui/screens/dashboard.py`) has two fixed panes, and `←→` only moves the selection between them.
Everything deeper is a chain of separate screens in `src/gait/ui/screens/history.py`: `CommitList` → `CommitReview` → `CommitFiles` → `PatchView`.
The goal is to walk that whole chain inside the split view, while the full screens stay available.

Intel from Pilot renders: at 51×21 both panes are usable with rows wrapping to two lines, and the footer takes 5 of the 21 lines.
At 39 columns rows wrap to three lines.

"left shall select the commit list" is read as **right**, as the following sentence says.

## Delivery

Five phases, one commit each, plus a pure move before the first.
Codex implements one phase at a time and stops, Claude reviews and commits, then sends the next phase.

## Phase 0: move the shared commit text helpers (pure move)

Move `column`, `commit_label` (from `dashboard.py`) and `detail_heading` (from `history.py`) unchanged to the new `src/gait/ui/widgets/commit_text.py` and update the imports.
This avoids an import cycle between the dashboard and the history screens.

## Phase 1: drill-down split panes

### Levels and window

| Level | Pane | Content |
|---|---|---|
| 1 | Worktrees / workspaces | today's left list |
| 2 | Recent commits on {branch} | today's right list |
| 3 | Commit details | heading, metadata, body, changed files with counts; scrolls |
| 4 | Changed files | indented tree |
| 5 | File diff | patch of the selected file; scrolls |

Two panes are visible.
The focused pane is the left one, and the right pane previews its selection and follows `↑↓`.
When it cannot drill down further, the focused pane is the right one, next to its parent.
That is level 5, and level 3 of a commit without changed files.
Level 1 always stays left, so moving through the worktrees never shifts the layout.

```text
[1*|2 ] → [2*|3 ] → [3*|4 ] → [4*|5 ] → [4 |5*]
commit without files:     [2*|3 ] → [2 |3*]
```

### Focus colors

- Only the focused pane uses the blue highlight.
- The selected row of an inactive pane keeps its `•` marker on a gray background, in the parent as well as in the preview. This is a change in `SelectList.row_text`.
- The text panes (levels 3 and 5) have no selected row, so their heading is blue when focused and gray otherwise.

### Keys in the split view

- `→`: one level deeper. At the deepest reachable level it does nothing. At level 1 or 2 with nothing deeper to show, stay and show the reason banner.
- `←` and `esc`: one level back. At level 1 they do nothing (until phase 2).
- `tab` / `shift+tab` stay as aliases of `→` / `←`.
- `↑↓`, `PgUp/PgDn`, `Home/End`: move the selection in lists (levels 1, 2, 4), scroll in text panes (levels 3 and 5, three lines per `↑↓`, as in `ScrollScreen`).
- `⏎` opens the full screen of the focused pane:
  - 1: as today (`CommitList`, or the reconcile screen for the incoming main upstream row).
  - 2: `CommitList` with the commit selected.
  - 3: `CommitReview`.
  - 4: `CommitFiles` in `diff` mode with the file selected and no filter.
  - 5: `PatchView` of the file.
- `F11` opens the full screen too. At level 1 it opens `Worktrees` (S02) with the same row selected, if that row is listed there.
- The checkout actions (`r m b l w f F p`) show and work on levels 1 and 2 only. `c` and `A` work on every level. Level 3 adds `d` (whole diff), level 5 adds `h` (syntax).
- Footer: `←→) navigate panes` replaces `←→/tab) switch pane`, and `F11) single pane view` is new.

### The full screens

- `→` does the same as `⏎` and `←` the same as `esc` in `CommitList`, `CommitReview` and `CommitFiles`. These aliases stay out of the footer.
- `PatchView` keeps `←→` for the previous and next file on wide terminals.
- `CommitReview` gets `↑↓` and paging to scroll, as the split level 3 has.

### F11 in the full screens

- `CommitList`, `CommitReview`, `CommitFiles`, `PatchView` and `Worktrees` get `F11) split view`.
- It pops back to the dashboard and shows the same position: level 2, 3, 4 or 5 (1 for `Worktrees`), with the same commit and file selected. A whole diff in `PatchView` maps to level 3.
- `CommitFiles` in a checkout tree mode with an unchanged file selected maps to level 4 with the first changed file.
- Chains started elsewhere (`Worktrees`, `RecentCommits`, fetched changes) work too: take `(ref, commits)` from the nearest `CommitList` or `RecentCommits` in the screen stack, select the matching checkout row, and pin that commit list in level 2.
- A pinned list stays while the same row with the same head is selected. Without a matching row, stay and show the reason.
- `esc` keeps popping one screen at a time, as today.

### Narrow terminals

Below 40 columns (one constant, `SINGLE_PANE_BELOW`) there are no split panes, the existing full screens are used.

- The dashboard shows only the worktrees list, at full width.
- `→` opens `CommitList`, and the chain continues in the full screens. `⏎` does what it does on a wide terminal.
- In `PatchView`, `←` goes back and `→` does nothing, so walking back with `←` works from every depth.
- `F11` is hidden, since there is no split view to toggle to.
- Shrinking the terminal in the split view at level 2 or deeper opens the full screens up to that level, so `esc` walks back one level at a time.
- Widening it again turns a full screen opened while narrow back into the split view at the same position. Full screens opened on a wide terminal stay.

### Implementation notes

- New `src/gait/core/file_tree.py`, pure: changed paths to indented rows. A directory with a single file becomes one line, chains of single directories are compacted, directory rows are not selectable.
- New `src/gait/ui/widgets/drill_panes.py`: the details, files and diff panes, each a heading plus a `SelectList` or `VerticalScroll`. Reuse the `PatchView` and `CommitReview` rendering by extracting it to `commit_text.py`; the split diff wraps long lines.
- Load only the visible panes, await the loads in the key handlers like `refresh_commits` does today, and skip reloading an unchanged commit or file.
- Git errors show in the reason banner.
- `Dashboard` holds the focus level. It is not saved: every start is at level 1. Remove `ScreenState.pane`.
- A new files state `S01-files` resets when the commit changes.
- After returning from another screen, reload the visible panes and lower the level if it has become empty.
- Update `HelpDialog` with the main screen keys.

## Phase 2: repositories, left of the worktrees

- New level 0, pane `Repositories` (S31): `←` or `esc` at level 1 opens it with the open repository selected.
- Rows: repository name and shortest path, `(open)` on the current one, last row `open path…`.
- Sources, deduplicated by resolved path, missing or non-Git directories left out: the recently opened history, the cherry-pick targets in `UiState.recent_repositories`, and the Paseo projects.
- The right pane previews the branches and worktrees of the highlighted repository. It is a separate read-only list, so the saved selection of the open repository stays untouched. Load it in an exclusive worker and reuse the already fetched Paseo overview.
- `→` or `⏎` opens the highlighted repository and goes to level 1. For the open repository it only goes back. `open path…` opens `PathPicker`; a URL or a non-Git path shows a reason.
- Switching saves the current UI state, then replaces repository, state store, UI state and operation, and builds a fresh dashboard. A failure keeps the old repository.
- `←` and `esc` at level 0 do nothing. `F11` and the checkout actions are hidden there.
- New `src/gait/core/repositories.py`: history of primary checkout paths in `$XDG_STATE_HOME/gait/repositories.json` (default `~/.local/state/gait/`), most recent first, at most 20, written atomically. Record on start and on every switch. An unreadable file counts as empty and never blocks the start.
- Tests must never touch the real file: an autouse fixture in `tests/conftest.py` sets `XDG_STATE_HOME` into `tmp_path`.

## Phase 3: action menu overlay

- `a) actions` on the dashboard (levels 1–5) opens the modal `ActionMenu` (S32) for the selected checkout, new in `src/gait/ui/dialogs/actions.py`.
- Fixed numbers, each with its letter:

| No. | Key | Action |
|---|---|---|
| 1 | `r` | rebase+ff into main |
| 2 | `m` | merge into main |
| 3 | `b` | base/base |
| 4 | `f` | fetch --all (`F` on a remote branch) |
| 5 | `p` | pull |
| 6 | `x` | cleanup |

- Unnumbered below: `f` fast-forward (remote branch rows only), `l` commits, `w` worktrees & workspaces, `c` continue and `A` abort (only during an operation).
- Number, letter, or `↑↓` plus `⏎` run an entry; `esc` or `a` close.
- Unavailable entries are dimmed, and choosing one closes the menu and shows why. Cleanup needs a local branch other than main; rebase is unavailable on a remote branch.
- Actions go through the existing `GaitApp.dashboard_action`.
- On small screens (below 60 columns or 25 rows) the dashboard footer hides `r m b l w f F p` and keeps `a) actions`. The keys still work.
- The list stays usable in small windows, docked like the other dialogs.

## Phase 4: remotes screen

- `o) remotes` on the dashboard (levels 1 and 2) and in the action menu opens the full screen `Remotes` (S33), new in `src/gait/ui/screens/remotes.py`.
- One heading row per remote with its fetch URL, then its branches. A branch tracked by a local branch shows incoming and outgoing counts and the local name, others show `untracked` dimmed.
- `⏎` opens the commits of a remote branch in `CommitList` (the usual chain), `f` runs `fetch --all` (existing `FetchScreen`), `p` pulls the current branch (existing pull flow), `esc` goes back.
- It reloads after returning from fetch or pull. Without remotes it says so.
- The footer entry is hidden on small screens like the other actions.

## Phase 5: wording

- Rename the footer label `move` to `navigate` for every `↑↓` binding which has it (`screens/base.py`, `dialogs/cherry.py`), and any `←→` one with that label.
- Other labels such as `choose` or `scroll` stay.
- `ai/plans/` and `ai/mocks/` are historical records and stay unchanged, as does `scripts/°base/`.

## Tests

- `tests/test_file_tree.py`: the tree rows.
- New `tests/test_drilldown_ui.py`: the window at every level, `→`/`←`/`esc`, previews following the selection, focus colors, `⏎` at every level, `F11` both ways (including a chain from `RecentCommits` and from `Worktrees`), the full screen chain at 39 columns, resizing across the breakpoint in both directions, a commit without files, restart at level 1.
- Repositories: history file, listing sources, preview, switching there and back, `open path…`, failure cases.
- Action menu: every number and letter, dimmed entries, remote row, compact footer, small window.
- Remotes: counts, untracked branches, no remotes, `⏎`, `F11` from its commit list.
- Adapt the dashboard tests in `tests/test_navigation.py` and `tests/test_fetch_pull_ui.py`.
- Snapshots: new ones for levels 3–5, single-pane, repositories, action menu and remotes. Update changed ones per phase and review every diff.

## Docs

- `README.md`: a short "Main screen" section for navigation, `F11`, narrow terminals, repositories, action menu and remotes.
- `CLAUDE.md`: where the drill-down lives, the pane window, and the test isolation of the global state file.
- `CHANGELOG.md`: lines under Unreleased.

## Verification

- `uv run pytest` and `uv run pyright` after every phase.
- Pilot renders at 51×21, 39×21 and 100×30 of every level.
- A run in a real PTY for `F11` and the arrow keys.

## Out of scope

- Sliding animation, and a user setting for pane widths or the breakpoint.
- Cloning a repository from a URL, and opening the repository list when Gait starts outside a repository.
- Pulling another branch than the current one from the remotes screen.
