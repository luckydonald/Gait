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

## Compatibility with luckydonald/base

Gait is compatible with repositories built on [luckydonald/base](https://github.com/luckydonald/base).

- Updating a branch from `base/base` suggests a merge or a rebase, depending on how the branch got the base before.
- Conflicts in the `ai/prompt.md` logs are merged automatically.
- The AI tool settings are synced before committing, so that the settings check of the pre-commit hook passes.
- Deleted memory files get their `Deleted Memory:` line, so that the commit message hook accepts the commit.

### AI tool settings sync

When a rebase, merge or cherry-pick commits a change to a settings file, Gait runs the checkout's own settings sync and stages the result.
Gait asks the script which files are settings, so the script has to be recent enough to offer `°settings_lib/api.py`.
An older or broken script is skipped, and its warning is shown if the commit then fails.

If the sync would drop an entry, or bring back one the commit removes, Gait stops and shows the diff.
Choose **apply sync** or **commit without sync** in the terminal UI, or run one of these in the shell.

```sh
gait continue --sync-settings
gait continue --skip-settings-sync
```

**commit staged…** in the checkout changes screen offers the same preview before asking for the commit message.
Patch transfers are left unchanged, because `git am` doesn't run the pre-commit hook.

### Memory deletion markers

The base repository rejects a commit which deletes a memory file, unless its message ends with a `Deleted Memory: <name>.md` line per file.
When a rebase, merge or cherry-pick replays such a deletion without the line, Gait adds it and commits.
It asks the checkout's own hook script which lines are missing, so the script has to be recent enough to offer `check_message`.
In a rebase, that is the script of the destination branch and the commits replayed so far.
An older or broken script is skipped, and its warning is shown if the commit then fails.

If the commit deletes a memory file which the original change kept, for example after resolving a conflict or in a revert, Gait stops and shows the diff.
Choose **add markers and commit** in the terminal UI, or run this in the shell.

```sh
gait continue --confirm-memory-deletion
```

**commit staged…** in the checkout changes screen lists the lines it will add below your message.
Patch transfers and rebases started with Git are left unchanged, because `git am` and `git rebase --continue` don't run the commit message hook.

### Commit message trailers

The base repository also rejects commit messages with a `Co-Authored-By` or `Claude-Session` git trailer, which older commits often have.
When such a commit fails in a rebase, merge or cherry-pick, Gait shows the lines it would remove and the message which is left.
Choose **remove and commit**, or **remove from all further commits** to not be asked again during this operation.
In the shell, run one of these.

```sh
gait continue --remove-trailers
gait continue --remove-all-trailers
```

Only real trailers are removed, as far as `git interpret-trailers` recognises them at the end of the message.
A message which only names one in its subject or text is accepted and stays unchanged.
As with the memory markers, the checkout's own hook script decides, so it has to offer `check_message`.
An older version of that script rejects every mention, which Gait reports with the failure if removing lines can't fix it.
Patch transfers and rebases started with Git don't run this hook.

## Develop

```sh
uv run pytest
uv run pyright
uv run gait .
```
