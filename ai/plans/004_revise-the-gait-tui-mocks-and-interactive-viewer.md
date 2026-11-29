# Revise the Gait TUI mocks and interactive viewer

## Summary

Update [the Markdown screen plan](/Users/user/Documents/programming/Python/Gait/ai/plans/002_gait-tui-screen-mocks.md) and [the standalone HTML viewer](/Users/user/Documents/programming/Python/Gait/ai/mocks/tui-mocks.html) together. The revised viewer will demonstrate the keyboard flows with sample data.

## Screen changes

- **S01.** Render all of `paseo ✓` as green foreground text on the normal title-bar background. Give the colorized branch names and SHA a dark background inside the yellow resume banner. End the selected worktree row’s highlight at the pane divider and leave the commits pane unselected.
- **S03 and S05a.** Split operation setup into left-hand controls and a right-hand steps preview. Put conflict mode above the selectable `➤ Start rebase` or `➤ Start merge` row. Move action keys into the footer. Up and Down select the branch, main, or start row, and Enter’s label follows the selection. The two change actions open sample branch pickers. On the start row, Enter opens the commit preview, and `s` opens it from any row. In both commit previews, add `➤ Continue` as the last selectable row. Enter edits the selected message or starts the operation from Continue, and `s` starts it directly.
- **S06, S08, and S11.** Show conflicting counts in red and applied counts in green. Color positive additions green, negative removals red, and zero counts gray. Give `bot/polls.py` in the whole-file picker title the terminal code treatment.
- **S13.** Frame the commit message and metadata in a mock nano screen with a filename header and the supplied two-row shortcut layout. Replace the simulated save action with `^X Exit`. Ctrl+X and its chip return to the edited commit preview when opened from S05a, or to the pending message preview when opened from conflict resolution. Keep the detached-editor mock available for its separate workflow.
- **S22 and S22a.** Add a selectable `➤ Start cherry-pick` row and give it an `⏎ cherry-pick` footer action. Move edit shortcuts into the footer and make `e` an alias for Enter on editable rows. In the cross-repo dialog, choosing the path row opens the path picker.
- **S25, S26, and S29.** Make Enter and `y` perform the same cleanup step and advance to the next one. Mark each completed action in the result summary with `✓` and reserve `⟳` for work in progress. In confirmation dialogs, reserve a marker column so labels stay fixed. Enter and `␣` activate the selected button, Tab and Shift+Tab wrap, and Escape cancels. Destructive dialogs open with Cancel selected.

## Diff navigation

- Close the right edge of each resolved-hunk box and invert the line-number column. Label Enter `change resolved hunk` and reopen the chooser for the current hunk.
- Use Down/F7 and Up/Shift+F7 to move between hunks in a sample with two files. At a file boundary, show `Go to next file?` or `Go to previous file?` with the filename. Pressing the same direction again confirms, Enter also confirms, and Escape preserves the current hunk. Moving up from the first hunk of the first file leaves the selection in place.
- At the final hunk of the final file, offer `Finish resolving` once all open hunks are resolved. If any remain, show how many are open and return to the first unresolved hunk. Finishing returns to the conflict overview with the files marked resolved and `n Continue rebase` enabled. That key resumes simulated operation progress.

## Shared presentation and paths

- Invert only the key portion of terminal shortcut labels and use `␣` for Space. Remove the rules beneath inverted title bars and before footers. Use an internal footer separator in the HTML source so overlays can still replace the parent’s shortcuts. Keep structural rules inside screen content.
- Add a literal space between each HTML screen ID and title. Remove parenthesized screen references from rendered mocks and replace them with action labels where needed. Keep IDs in headings, the index, and URL hashes.
- Document iTerm2 path links in the plan. A real terminal can wrap a path label in an OSC 8 `file:` hyperlink using an absolute, percent-encoded path. Command-click opens it, and a `#line` fragment can target a line through Semantic History. The HTML mock will use a clickable path to open its corresponding preview, such as S12’s commit message file opening the mock editor. [iTerm2 OSC 8 documentation](https://iterm2.com/3.6/documentation-one-page.html)

## Verification

- Open the viewer from disk in headless Chrome. Check all-screens coverage, box alignment, valid targets, copyable headings, and the absence of parenthesized screen IDs in rendered text.
- Exercise both setup modes, selection-dependent footers, the two ways to start from commit preview, Ctrl+X, cherry-pick editing and start, cleanup aliases, and confirmation wrapping and cancellation.
- Walk both file boundaries, undo a resolution, check the unresolved guard, then finish resolving and continue from the overview. Verify color and TTY toggles, hash reloads, and overlay footer replacement.
- Compare the revised Markdown mocks and behavior notes with the viewer. Leave the two files uncommitted.
