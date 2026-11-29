# Changelog

## Unreleased

- Added the Gait command, version output, and initial terminal chrome.
- Documented editable installation with `uv tool install . --editable`.
- Refreshed the commit message draft when `gait continue` stops at a new conflict.
- Added replay of resolved commits when the destination branch advances during a rebase and fast-forward.
- Added split-pane navigation from worktrees to file diffs, with F11 to switch layouts and automatic full screens below 40 columns.
- Added a repository list to the left of worktrees, with checkout previews, recent history, and switching between local Git repositories.
- Added a numbered dashboard action menu and a compact footer for small terminals.
- Added a remotes screen with branch tracking counts and shortcuts to commit history, fetch, and pull.
- Added the AI tool settings sync of luckydonald/base to replayed commits and **commit staged…**, with a review before anything gets dropped or restored.
