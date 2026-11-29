# Gait

Gait is a terminal interface for Git operations and conflict resolution.

## Install

Install Gait from this checkout with [uv](https://docs.astral.sh/uv/).
Gait requires Python 3.14 or later.

```sh
uv tool install . --editable
```

Run `gait /path/to/checkout` from any directory, or run `gait` in the checkout you want to open.
Use `gait --version` to check the installation.

## Main screen

Use ↑/↓ to select a row or scroll the focused pane.
Press → or Tab to move from worktrees through commits, commit details, changed files, and the selected file's diff.
Press ←, Shift+Tab, or Esc to go back.
The blue highlight shows which pane receives your keys. A gray highlight marks the selection in the other pane.

From worktrees and the panes to its right, Enter opens the focused view as a full screen.
F11 switches between the full screen and the split view while keeping your selection.
Below 40 columns, Gait uses full screens and hides F11. Use → and ← to walk through the same views.

From worktrees, press ← or Esc to browse repositories. The list includes repositories opened in Gait, recent cherry-pick targets, and Paseo projects.
Use ↑/↓ to preview a repository, then → or Enter to switch to it.
Below 40 columns, the repository list fills the screen.
Select **open path…** to enter a local Git checkout path, then press Shift+Enter to submit it.
Gait remembers recently opened repositories in `$XDG_STATE_HOME/gait/repositories.json`. The default is `~/.local/state/gait/repositories.json`.

Press `a` from worktrees through the file diff to see actions for the selected checkout.
Use the numbers 1–6, the displayed letter, or ↑/↓ and Enter to select an action. Press Esc or `a` to close the menu.
Below 60 columns or 25 rows, the footer shows `a` in place of the individual checkout shortcuts. The shortcuts still work on the worktree and commit-list panes.

Press `o` from worktrees or commits, or choose **remotes** in the action menu.
Remotes shows the fetch URL and the incoming (↓) and outgoing (↑) commits for each local branch tracking a remote branch.
Press Enter to open a remote branch's history, `f` to fetch all remotes, or `p` to pull the current branch.

## Resolve conflicts

Use ←/→ in operation setup to choose **direct editor** or **continue mode**. Gait remembers the last choice for this repository across rebase, merge, and cherry-pick setup.

Continue mode pauses the operation and prints the path to `.gait/continue.md` inside Git's common directory, usually `.git/.gait/continue.md`.
Share that one path with an AI to give it the operation details, unresolved files, and commands.
The file uses absolute paths, so it also works when the operation is running in a linked worktree or the AI starts in a different directory.
`gait continue` updates the handoff if it stops at another conflict.
Use `gait resolve` to return to the interactive resolver and `gait status` to see the saved operation.

## Resume a rebase

If the destination branch gains commits during a rebase and fast-forward, Gait pauses before updating the branches.
Choose **Replay** in the terminal UI or run `gait continue --restack` to replay your resolved commits onto the new tip.
Use `gait abort` to restore the original feature branch.

## Clean up a merged branch

Select the branch in **Worktrees & workspaces** and press `x`, or run `gait cleanup <branch>`.
The terminal UI marks the active step with a yellow `⟳` and shows the result of each step.
Press `a` for **auto all**, Enter or `y` to confirm one step, `n` to skip it, or `q` to leave.
Automatic cleanup pauses for confirmation before removing a dirty checkout and stops if a step fails.
Available steps include archiving a Paseo workspace, removing a Git worktree, deleting the merged branch, and clearing its saved operation and handoff. Backup tags remain available.

## Develop

```sh
uv run pytest
uv run pyright
uv run gait .
```
