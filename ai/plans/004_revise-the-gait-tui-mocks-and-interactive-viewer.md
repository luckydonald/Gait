# Revise the Gait TUI mocks and interactive viewer

The viewer revision and follow-up styling changes are complete. See [Implementation handoff](#implementation-handoff) for the decisions and verification that carry forward to the terminal application.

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

## Implementation handoff

Use the [product brief](../initial.md) for Git behavior, the [screen plan](002_gait-tui-screen-mocks.md) for the screen and keyboard contract, and the [HTML viewer](../mocks/tui-mocks.html) for a runnable example. Open the viewer from disk and choose **interactive** to walk the flows. The viewer uses fixed sample data and browser history. The TUI toolkit, live Git operations, editor integration, and persisted operation state remain application work.

### Flow decisions

| Flow | Behavior to carry forward |
| --- | --- |
| Setup and preview | Keep controls beside the steps preview. Up and Down select branch, destination, or Start. Enter shows the selected action in the footer. Enter on Start or `s` opens the commit preview. In the preview, Enter edits the selected commit message or starts from `➤ Continue`. Here `s` starts from any row. |
| Commit message editing | Return to the selected commit in the preview or show pending metadata edits in the conflict overview, depending on the caller. The nano mock demonstrates Ctrl+X as the editor's exit key. Terminal editors take over the terminal and Gait resumes when they exit. Detached editors use the separate watch screen and file updates. |
| Cherry-pick | Use `➤ Start cherry-pick` in both dialogs. Enter and `e` edit the selected destination or path row. Enter on Start starts the operation. In the path picker, Enter takes the highlighted entry into the input and Shift+Enter submits the path. |
| Cleanup and results | Enter and `y` confirm the current cleanup step. Advance the selection and relabel the footer for the next step. `n` skips. Show `✓` for finished actions and `⟳` for work in progress. Cleanup follows a successful operation. |
| Confirmation | Default to Cancel for destructive actions. Reserve a marker column to keep both labels in place. Enter and Space activate the selected button, Tab and Shift+Tab wrap, and Escape cancels. Give the dialog exclusive control of the footer and active shortcuts. |

### Conflict state and navigation

- Track the selected file and hunk, each chosen resolution, and the count still open. Reopening a resolved hunk should preselect its saved choice and show the matching preview. Undo reopens it and updates the count. A whole-file choice updates the affected hunks in that file.
- Down or F7 advances and Up or Shift+F7 reverses. At a file boundary, show the adjacent filename. The same direction key or Enter confirms, and Escape preserves the current hunk. Moving above the first hunk keeps the selection in place.
- At the final boundary, offer `Finish resolving` when all hunks are resolved. If hunks are open, report the count and offer to jump to the first. Finishing returns to the overview and `n` resumes the operation. Keep these as distinct actions so reviewing a resolution cannot accidentally advance Git.
- The viewer uses two files and three open hunks to exercise both file boundaries, undo, and the unresolved guard. The application needs stable file and hunk identity through edits and refreshes. Derive continuation eligibility from current Git and resolution state, including after edits made outside Gait.

### Rendering lessons

- Set title-bar foreground and background explicitly. Keep the full Paseo status green and ahead/behind counters light on dark gray. In the yellow resume banner, put branch-role and SHA colors on dark cells. Stop a dashboard selection at its pane divider.
- Use `Key) label` with black text on white for the key and closing parenthesis, and light text on the gray footer for the label. Use `␣` for Space. Keep rules for content separators. The viewer's explicit footer delimiter lets dialogs replace the parent shortcuts independently of any visible rules.
- Scope styling to the relevant cells. End dim styling before drawing path-picker borders. Give resolved hunks a closed frame and an inverted line-number column. Use red for conflicting or removed counts, green for applied or added counts, and gray for zero. Check glyph widths and contrast in real terminals as well as browser mocks.
- Display paths in code style. The HTML links the sample commit-message path to the editor preview. A terminal can emit an OSC 8 link with a percent-encoded absolute `file:` URL and optionally a line fragment for iTerm2 Semantic History. Keep the path readable and copyable without hyperlink support. [iTerm2 OSC 8 documentation](https://iterm2.com/3.6/documentation-one-page.html)

### Verification and remaining work

Headless Chrome rendered 82 mocks and 32 aligned dialog instances from disk. All 45 fenced Markdown examples matched the browser. Checks covered setup and preview, nano exit, cherry-pick, cleanup, confirmation wrapping, both file boundaries, undo, the unresolved guard, continuation, hash reloads, overlay footer replacement, and color and TTY toggles. Computed styles confirmed the dashboard counter contrast, green Paseo text, normal borders around dimmed path entries, and black-on-white shortcuts.

For live behavior, use disposable Git repositories to verify detection, staging and undo, backup and abort, adoption of existing Git operations, resume after external edits, and cleanup. Use terminal checks for key reporting, editor handoff, cell widths, and OSC 8. Verify stable `gait:` output and exit codes for piped `gait continue` and the no-TTY resume path. An earlier `base/base` merge and the optional `rerere` strategy remain [open points](002_gait-tui-screen-mocks.md#open-points).
