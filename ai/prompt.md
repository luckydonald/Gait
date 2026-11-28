# AI query log file

#### General AI development guidelines:
- You may refer to `ai/refrences` for code examples of other plugins or extra documentation provided for this task.
- When writing code, follow these guidelines:
  - Always prefer the early-return pattern to reduce nesting of `if`s, etc.
  - Similarly, prefer `if …` -> `continue`/`return`/`break` early in loops over large nested blocks.
- Language/stack-specific style constraints (Vue/TS frontend, Python backend, …), including test-writing expectations, now live in the `code-style` skill under `ai/skills/code-style/references/` — apply those instead of repeating them here.
- Remember to update the `/CHANGELOG.md` and `/README.md` if existent (including other pre-existing documentation).
- If you want to write Markdown summaries of the task you just did (only if specifically asked for by the user!) write those to `ai/summaries/` folder, and never into the root folder.
  - However, usually you don't need to write Markdown summaries.
- Please prefer to use the read file tool over weird constructs with `cat` etc. Terminal should not be needed for searches most of the time, either.

----

#### Previous user prompts:

❯ Read [@`ai/initial.md`](./initial.md) and create a plan containing TUI screen mocks for all the mentioned menus/views in a plan.

This plan with code blocks with ascii/uft8 art for each screen is the goal, not any implementation, that will be later.
I am aware of the limitation of raw text vs the styling options a terminal has, so those styling options may be added as text under that code block of that screen.
In other words we're creating display mocks or terminal screen previews or however you name it.
Again, for this plan you don't need to draft any code, research libraries, etc. Only the `md.md` [/code-style](./skills/code-style/SKILL.md) and the `initial.md` file are relevant here.

❯ #### Conventions
_role tag_: `(main)` is good, but replace `(feature)` with `(branch)`.
- _In the following S03 the roles are: base/base (feature) merged into deploy4 (main)._ So `base/base (branch)`
- if it's not the main branch we have checked out (or because of other reasons like cli flags) merge into, call it `(destination)`

#### S01 Dashboard (start screen)
- _The `!` banner only exists when `.git/.gait/` holds resumable state; yellow background._: And detection for generic `rebase` or `merge`conflicts, so inspect normal git state, allowing to fix that too.
- Hitting enter makes the commit split fullscreen, resulting in a listing where you can see the details of that commit. Hitting enter there again goes to the file changes list of that commit. (possibly that's already planned somewhere)

#### S04 base/base direction picker
add what is currently detected.
- detect:
  - rebase: we branched off on a commit from `base/base`
  - merge: we had a merge commit of `base/base` into the current.
  - both: rebase is not possible after merge, so this is basically merge.
- have ` (recommeded)` at the option for that
- draw the non-recommended option gray, and ask for another confirmation before doing that rebase with a previous merge-into in that branch, as it will most likely fail (or can we auto-reapply those? I'd like to discuss that with you before we draw a new version of the screens)

#### S05 Progress
- this should (auto) scroll the stuff, if we i.e. have 200 commits to rebase it could be too long. Arrow up/down and page up/down scroll (3 lines or page - 1 lines; at least one line should be the same as visible before).
- `⏎ resolve now` & `C switch to continue mode` make no sense _while running_.
  - Instead space for pause (after current step), which would enable the continue mode.
  - continue mode would do pause for you, basically, so after current commit.
- `A abort` would need to undo the whole rebase/merge whatever (including runs based on preexisting git conflicts, or continue stuff.
- `A abort` needs to have a confirmation dialog (those would always default to having cancel selected, so hitting enter carelessly will close it and nothing happened. You need to navigate to the left (arrow keys) to the OK button and hit enter there. The buttons are red for OK (destructive operation) and green for Cancel. The selected button is full filled with a marker, and the other(s) are an outline in their color only. So basically the active gets the fill and the outline, otherwise just the outline. And the extra dot marker makes sure it's really clear which one is selected.
- this confirm dialog would be a reusable overlay screen of its own.
- it would be kinda nice to preview the list of commits first (new screen), having a commit message editor for them already (enter on the selected commit)

#### S06 Conflict overview (landing page)
- It's unclear how this would handle too many files to display. Probably scroll as in **S05**?
- Probably we should just merge the file browsers, where you just basically have a mode toggle (tab):
   - display only those options available
   0. conflicts (sub-variant of diff, filtered to the remaining conflicts)
   1. main checkout (so just a file browser)
   2. worktree checkout (if pwd is that git worktree or we merge something which has one etc.)
   3. diff (basically the previous described diff file browser)
   4. staged changes (the current pwd or the conflict (diff)) (sub-variant of diff, filtered even more)
   5. unstaged changes (the current pwd or the conflict (diff)) (sub-variant of diff, filtered even more)
- Removed keybinds: 
  - `d`: this is now _browse files_
  - `e`: this is now _browse files_
  - `⏎`: file is not clear, hence we got _browse files_ now.
- Changed keybinds:
  - `⏎`: browse files (opens file browser in _conflicts_ mode)
  - `e`: Edit commit message & metadata
- Kept keybinds:
  - `o`: Original commit diff
  - `C`: Switch to continue mode
  - `A`: Abort

#### S07 Original commit diff
- Use arrow keys for prev/next file primarily
  - german keyboard local needs `alt` +`5`/`6` for brackets which is inconvenient
- Also `F7` at the end of one files would go to the next.

#### S08 Diff file browser
- Use `•` as selection marker, not `▸`, which could be mistaken for an extendable tree view
- The selected element shall be also be with colorized background

#### S09 Diff file viewer
- `1 take deploy4`, `2 take feature/polls`, `3 both, deploy4 first`, `4 both, feature first`, `e edit`: those should be in the keyboard shortcut footer, not inline.
- add leading spacing to the unchanged lines/applied lines (after the symbol) to have the code start on the same column as in the diff stuff.
- Up down arrows also moves to next/prev hunk.
- remove redundant `⇧F7` in header.
- enter opens a sub menu overlay for the 1-4 + lines edit options, where you select up top, and get an preview below (new overlay screen).
- what is `W  whole file…` supposed to do?
  - ah, take a whole file from one side, instead of granular control.
  - Call it `A  resolve whole file (all hunks)` instead.
- _whole_ is a better word than _full_ either way, use that throughout the "full file" stuff (all screens).
- branch name shall be `…`-ified if terminal is too small, the `(main)` aka. `(dest.)` and `(branch)` are more important.

#### S10 Hunk after resolving
- love the `u undo` idea!
- move keys into footer again for that selected hunk.

#### S11 Whole file picker
- also name it _whole file_, see corrections in **S09**.
- _When the file was already changed, the third entry reads `Edit full file in editor` and is preselected._: Doesn't it already? So would it read differently before, or is it just about the preselection?

#### S12 External editor session
- `nano` replaces the terminal screen, so we can't really display that progress page in that case?
  - we have to detect that somehow, I believe
- `^C` should not kill us accidentally here, but rather send `^C` to the editor.
  - we still need a mechanism to `^C` the menu, too. Possibly a `press ^C again to …` with a 1 second timeout until it goes back to the normal subprogram behaviour.
  - do we need to implement other `^…` commands to relay?

#### S12a Excerpt file content (inside the editor)
- The information about where we are should not be indented.
- Isn't there a `@@@ something @@@` patch format we can use instead of guessing the language?
- We can add ` via Gait (PID 123)` to that header.
- Explain _diff3 ancestor section_.

#### S13 Commit message & metadata file
- Have it start with:
  ```
  %% Rebasing commit №3 abc123deadbeef000010aee123 %%
  %% from branch 'feature/polls' onto 'deploy4' %%
  (empty line)
  %% Edit commit message and/or metadata below %%
  (empty line)
  (body)
  (empty line)
  (table)
  ```
- Do we even need the `#` escape?
- Merge variant first line replaces the two rebase ones above.

#### S14 Commit message preview in TUI
- _`✎` markers_ **+ text label** _yellow until the commit is written._

#### S15 Repo file browser
- use `•` for selection (as previously noted)
- text color: matching `✗`/`✓`.
- Selected element uses color for background
- Label what `✗`/`✓` means; move the icons after the name
- Do we need a `✎`?
- Collapse single-entry folders into writing it with slash.
   - `foo/bar/file.txt` if there's only `bar` in `foo` and only `file.txt` in `bar`.

#### S16 Repo file viewer
- _Syntax highlighting if available, otherwise plain_:
  - all file text displaying views should do that
  - toggle with `h  syntax highlighting` (or `s` if that conflicts? Help (if even used) can be `?` though.)

#### S17 - S28
Not yet inspected.

