# Gait: TUI screen mocks

## Context

`ai/initial.md` describes Gait, a standalone TUI that replaces PyCharm for merging, rebasing and conflict resolution.
Before any implementation, we want a visual agreement on every screen the spec mentions.
This plan holds one text mock per screen/view, with styling notes underneath where plain text can't express it.
No Gait code, no library choice for Gait itself.

After approval, the mocks become an interactive HTML viewer (see **Deliverable**), so keyboard navigation and colors can be tried out.

Revision 4 incorporates viewer feedback on action rows, shortcut styling, diff navigation, and confirmation dialogs.

## Conventions used in all mocks

### Wording

- Example repo: `~/Documents/programming/Python/DockerTgBot`, main branch `deploy4`, branch to merge `feature/polls`.
- Never "ours/theirs" or "mine/theirs", the UI always names the real branches with a role tag:
  - `(main)`: the main branch we merge into, e.g. `deploy4 (main)`.
  - `(destination)`, short `(dest.)`: what we merge into when that isn't the main branch (other checkout, CLI flags, cherry-pick target, …).
  - `(branch)`: the branch that gets merged/rebased, e.g. `feature/polls (branch)`, `base/base (branch)`.
- On narrow terminals branch names get `…`-shortened first, the role tag is never shortened.
  Shortening works from the front, as later slash segments matter more for telling branches apart:
  - earlier segments collapse first, into a single `…/`.
  - the last segment shrinks last, down to its first and last char.
  - e.g. `feature/sync_todo/idk_what_im_doing/attempt3` → `…/idk_what_im_doing/attempt3` → `…/attempt3` → `…/att…3` → minimal `…/a…3`.
- The git term for a diff block is **hunk**.
- _Whole file_ (never "full file") for anything acting on a complete file.
- Backup tags are `bak/<full commit sha1>` of the tip before the operation.
  Everywhere in the UI (not only in the mocks) they shrink with the available width, down to `bak/12345…` (5 sha chars).
  The mocks use `bak/feed42e1…`.

### Colors and styles

- main/destination name and side: **blue**, branch name and side: **magenta**.
- Commit shas: **yellow** (git's own convention), everywhere.
- Shell commands and paths use bright grey on black. In iTerm2, an OSC 8 hyperlink can wrap a path label with an absolute, percent-encoded `file:` URL. Command-click opens it, and a `#line` fragment can target a line through Semantic History. The viewer links sample paths to the corresponding mock. [iTerm2 OSC 8 documentation](https://iterm2.com/3.6/documentation-one-page.html)
- Added lines: green background, removed lines: red background.
- ✓ green, ✗ red, ✎ yellow, ⟳ yellow, dimmed text = already applied / not relevant.
- File states, always written after the name and colored like their icon: `✗` unresolved conflict, `✎` edited by you in this resolution, `✓` resolved or applied cleanly.
- Lists: the selected row has a `•` marker and a colored background (not `▸`, which reads like a foldable node).
  `▸`/`▾` are only used for really expandable rows (merge commits in S20a, folders).
- All views showing file content have syntax highlighting where the file type is known, toggled with `h`.

### Keys and behavior

- Write shortcuts as `Key) label`. The key and closing parenthesis are black on white. Use light text on the gray footer for action labels. Use `␣` for Space. S01 also shows resume keys in its banner.
- Use a dark gray title bar with readable foreground text, including ahead/behind counters. Use rules inside the screen for content that needs a separator.
- `?` opens the help overlay (S27) on every screen, `esc` goes back one page, `q` quits (asks via S29 if an operation is in progress).
- Long content scrolls: `↑↓` by 3 lines, `PgUp/PgDn` by a page minus one line, so at least one line stays visible from before.
  Views following progress auto-scroll until the user scrolls manually, `End` resumes following.
- Going into a page and back out never loses state: selection, multi-selection, scroll position, filter, expanded rows, browser mode and directory.
  This UI state is also written to disk (`.git/.gait/ui.json`, not removed by the cleanup of an operation), so it survives a restart.
- Choosing an impossible option doesn't silently do nothing: a red banner above the footer says why, e.g. `Fast-forward only is not possible: deploy4 and origin/deploy4 diverged (1 local, 3 incoming commits).`
  It disappears on the next key press.

### S00 Common chrome

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ worktree DTB-polls  ⎇ feature/polls (branch)  paseo polls ✓

                                       …screen body…

 ! red banner for impossible choices, only when needed
 ↑↓) move   ⏎) open   ␣) select   esc) back   q) quit   ?) help
```

- Title bar: inverted (light on dark grey), `Gait` bold.
- Segment order by importance: repo, checkout, branch, paseo.
  - `⌂ main checkout` in the main repo dir, `⌂ worktree DTB-polls` inside a git worktree (bold, since it's easy to forget where you are).
    When space is tight it shrinks to `⌂ DTB-polls` / `⌂ main`.
  - The full Paseo status, such as `paseo polls ✓`, is green text on the title-bar background across screens. It names the paseo workspace of this checkout. Dim `paseo –` when paseo is unavailable and drop the segment when narrow.
- During an operation the title bar gets a yellow segment, e.g. `REBASE 3/4 feature/polls → deploy4`.

### S29 Confirm dialog (reusable overlay)

Used for every destructive or risky action (abort, force rewrite, discard edits, …).

```text
 ┌ Abort rebase? ──────────────────────────────────────────────────┐
 │                                                                 │
 │  feature/polls is reset to bak/feed42e1… .                      │
 │  deploy4 is untouched. Manual resolutions so far are lost.      │
 │                                                                 │
 │            ╭────────────╮    ┏━━━━━━━━━━━━┓                     │
 │            │    Abort   │    ┃  ● Cancel  ┃                     │
 │            ╰────────────╯    ┗━━━━━━━━━━━━┛                     │
 │                                                                 │
 └─────────────────────────────────────────────────────────────────┘
 ←→/tab/⇧tab) choose   ⏎/␣) Cancel   esc) Cancel
```

- The dialog footer shows its own keys and the currently selected button label.
- Cancel is initially selected on the right. Left selects the action and Right selects Cancel. Tab and Shift+Tab cycle and wrap.
- Enter and `␣` activate the selected button. Escape cancels.
- The destructive button is red and Cancel is green. Reserve a marker column in both button states so labels stay in place. The selected button fills its background and shows `●`.

- Frame red for destructive dialogs, neutral otherwise.

### S30 Path picker (reusable overlay)

Used wherever a local path is entered, e.g. the target repo in S22a.

```text
 ┌ Target repository ──────────────────────────────────────────────────────┐
 │ path  ~/Documents/programming/ba█                                       │
 │ ─────────────────────────────────────────────────────────────────────── │
 │ •  base/                    git repo ✓  branch mane                     │
 │    bash-scripts/            git repo ✓  branch main                     │
 │    Python/DockerTgBot-bak/  not a git repo                              │
 │                                                                         │
 └─────────────────────────────────────────────────────────────────────────┘
  type to filter   tab) complete   ↑↓) choose   ⏎) take into path   ⇧⏎) submit   esc) cancel
```

- Path ending in `/`: lists all files and folders in it.
  Otherwise: lists entries of the parent dir containing the typed fragment (here `ba`), matching part bold.
- `tab` completes up to the longest unambiguous prefix (`ba` → `ba`, nothing unique, list stays; `bas` → `base/`), like a shell.
- `⏎` on a list entry puts it into the path box for further editing, it never submits.
- `⇧⏎` submits the path box.
  `⌘⏎` / `ctrl⏎` submit too when the terminal sends them as distinct keys (not guaranteed without an extended keyboard protocol).
- Dim non-repository entries while keeping the dialog frame at its normal color. Submitting one shows the red reason banner.
- A git URL (`git@…`, `https://…`) in the box replaces the list with `remote URL, will be cloned into a temp dir`.

## Main menu

### S01 Dashboard (start screen)

`gait` or `gait <path>` opens this.

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  ⎇ deploy4 (main)  ↑0 ↓3 origin  paseo ✓
 ! Unfinished rebase: feature/polls onto deploy4, stopped at 3/4 (abc123de).  c) continue  A) abort
 Worktrees / workspaces                         │ Recent commits on deploy4
 • deploy4          (main)    .                 │  9f8e7d  11-27  [bot] Fixed /start for groups.
   feature/polls    ↑4 ↓3     ../DTB-polls      │  1a2b3c  11-26  ai: updated prompt
   fix/login        ↑1 ↓0  ✗  ../DTB-login      │  7c7c7c  11-26  [base] mcp: Updated bugsink.
   base/base        remote    –                 │  …
                                                │
                                                │
 r) rebase+ff into main   m) merge into main   b) base/base   l) commits   w) worktrees & workspaces
 f) fetch --all   p) pull   ↑↓) move   ←→/tab) switch pane   ⏎) open   ?) help   q) quit
```

- The resume banner has a yellow background. Branch names and SHAs keep their role colors against a dark background.
- The selected worktree row ends at the pane divider. The commits pane has its own selection marker when active.
- The banner shows when there is something to resume:
  - Gait state in `.git/.gait/` (own paused operation).
  - Plain git state of an operation not started by Gait (rebase, merge, cherry-pick or revert in progress, unmerged paths in the index).
    Then it reads `! git rebase in progress (not started by Gait), 2 conflicting files.   c) resolve in Gait   A) abort`, and `c` adopts it into the conflict resolve mode (S06).
- Because `c` belongs to the banner, the commits action moved to `l` (log).
- `↑4 ↓3` = ahead/behind the main branch, `✗` red = dirty worktree.
- `⏎` on the commits pane opens S01a fullscreen, `⏎` on a branch opens its commits in S01a too.

### S01a Commits fullscreen → commit → files

Step 1, the commits pane taken fullscreen (same list as S20, without the selection column when not opened from `l`):

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  ⎇ deploy4 (main)
 Commits on deploy4

 • 9f8e7d  11-27 09:12  Lucky Lucy   [bot] Fixed /start for groups.
   1a2b3c  11-26 22:40  Lucky Lucy   ai: updated prompt
   7c7c7c  11-26 18:03  Lucky Lucy   [base] mcp: Updated bugsink.
   …
 ↑↓) move   ⏎) commit details   /) filter   esc) back   ?) help
```

Step 2, `⏎` on a commit shows its details:

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  ⎇ deploy4 (main)
 9f8e7d1c   [bot] Fixed /start for groups.
 Lucky Lucy · 2026-11-27 09:12 CET · parent 1a2b3c

   The handler ignored the chat type, groups got the private greeting.

   bot/handlers/start.py      +6 −2
   tests/test_start.py        +14
 ⏎) changed files   d) whole diff   esc) back   ?) help
```

Step 3, `⏎` again opens the file browser (S08) in `commit` mode for that commit.

### S02 Worktrees & paseo workspaces

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  ⎇ deploy4 (main)  paseo ✓
 Worktrees & workspaces

   branch          path              vs deploy4  state    paseo workspace       agents
 • deploy4         .                 –           clean    DockerTgBot           1 idle
   feature/polls   ../DTB-polls      ↑4 ↓3       clean    polls                 2 running
   fix/login       ../DTB-login      ↑1 ↓0       ✗ dirty  login-fix             –
   –               –                 –           –        experiment (no wt)    1 idle

 feature/polls
   last commit  feed42  11-28 20:31  ai: updated prompt
   paseo        workspace "polls", created 11-27, 2 agents running
 ↑↓) move   r) rebase+ff   m) merge   P) cherry-pick from   x) cleanup   ⏎) commits   esc) back   ?) help
```

- Without paseo, the `paseo workspace` and `agents` columns are hidden and a dim line reads `paseo not found in $PATH, workspace integration disabled`.
- Rows for paseo workspaces without a git worktree are italic.
- `2 running` yellow: a warning that rebasing under running agents is risky, repeated in S03.

## Rebase + FF / Merge

### S03 Operation setup

`r` opens rebase setup and `m` opens merge setup. The operation controls sit beside an independent steps preview.

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  ⎇ deploy4 (main)  paseo ✓
 Rebase + fast-forward                               │ Steps preview
                                                     │
   Branch to merge  feature/polls (branch)           │ 1  Backup tag  bak/feed42e1…
   Main branch      deploy4 (main)                   │ 2  Rebase 4 commits onto main
   Target tip       deploy4 @ 9f8e7d                 │    ai/prompt.md auto-resolves
   ! Target is behind its remote                     │ 3  Fast-forward main (ff-only)
                                                     │ 4  Cleanup, one action at a time
 On conflicts                                        │
   (•) direct editor  ( ) exit, fix, gait continue   │
 • ➤ Start rebase                                    │
                                                     │
 ! 2 agents running in workspace "polls"             │
 ↑↓) move   ⏎) rebase   s) start   tab) rebase/merge   ←→) conflict mode   f) fetch   esc) cancel   ?) help
```

- Up and Down select the branch, main, or start row. Enter opens the appropriate branch picker or the commit preview. The footer reads `⏎) change branch`, `⏎) change main`, `⏎) rebase`, or `⏎) merge` for the current row.
- `s) start` opens the commit preview from any row. Tab switches the operation and Left/Right change conflict mode.
- The merge preview shows one merge commit in place of rebase and fast-forward. Both variants preview the `ai/prompt.md` auto-resolution.
- When the target is not the main branch, the second row reads `Destination (dest.)`.
- `!` lines yellow, `gait continue` in code style.

### S04 base/base direction picker

Opened by `b` in S01.
The recommendation comes from the branch history:

- branched off a `base/base` commit, no merge of it since: **rebase** recommended.
- a merge commit of `base/base` into the current branch exists: **merge** recommended.
- both: a rebase after such a merge is not sensible, so **merge** too.

```text
 ┌ base/base ──────────────────────────────────────────────────────┐
 │  base/base @ e737db2   12 commits not in deploy4                │
 │  detected  last base/base merge into deploy4: 4d4d4d (11-02)    │
 │                                                                 │
 │  • Merge base/base into deploy4  (recommended)                  │
 │    Rebase deploy4 onto base/base                                │
 │                                                                 │
 └─────────────────────────────────────────────────────────────────┘
  ↑↓) choose   ⏎) continue to setup   esc) cancel
```

- The non-recommended option is grey.
- Picking rebase after an existing merge asks via S29: `deploy4 already merged base/base in 4d4d4d, a rebase will most likely conflict`.
  _Pending discussion, see Open points._
- In the following S03 the roles are: `base/base (branch)` merged into `deploy4 (main)`.

### S05a Commit preview (before the run)

The start action in operation setup opens the commit preview. Edit messages here before starting the operation.

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  ⎇ deploy4 (main)
 Rebase 4 commits of feature/polls (branch) onto deploy4 (main)

    №  sha     message
    1  c0ffee  [bot] polls: Added poll model.
 •  2  deadbe  ai: updated prompt                      ✎ message edited
    3  abc123  [bot] polls: Added timeout.            ! touches bot/polls.py, also changed on deploy4
    4  feed42  ai: updated prompt

    ➤ Continue
 ↑↓) move   ⏎) edit message   u) undo edit   s) start   esc) back   ?) help
```

- The final selectable row is `➤ Continue`. Enter on that row starts the operation. Enter on a commit opens its message editor, and `s) start` starts from any row.
- `✎ message edited` is yellow. Apply the edit when replaying the commit.
- `!` yellow: a likely-conflict hint from comparing touched files, purely informative.
- Merge variant: the list is read-only context plus one editable entry `merge commit message`.

### S05 Progress

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/200 feature/polls → deploy4
 Rebasing feature/polls onto deploy4                                     3 / 200    following ↓

  ✓  backup tag     bak/feed42e1…
  ✓    1/200  c0ffee  [bot] polls: Added poll model.
  ✓    2/200  deadbe  ai: updated prompt           ai/prompt.md auto-merged, 14 lines appended
  ⟳    3/200  abc123  [bot] polls: Added timeout.
       4/200  feed42  ai: updated prompt
       5/200  1d1d1d  [bot] polls: Added /poll command.
       …
 ␣) pause after this commit   C) pause + continue mode   A) abort…
 ↑↓/PgUp/PgDn) scroll   End) follow   ?) help
```

- Auto-scrolls to keep the `⟳` line visible, `following ↓` turns into `paused scrolling, End to follow` after manual scrolling.
- `␣` pauses after the current commit and lands on a paused screen with `␣) resume`, `C) continue mode`, `A) abort…`.
- `C`: same pause, then exits into continue mode (S17).
- `A`: opens S29, then undoes the whole operation: branch reset to its backup tag, main untouched (or restored, if already moved), `.git/.gait/` operation state removed.
  Also for operations adopted from plain git state (git's own `--abort`) and ones resumed via continue mode.
- When a commit conflicts, the run stops on its own and opens S06, the line shows `✗ 2 files with conflicts`.
- Auto-merged notes in dim green.
- On a clean run this screen goes straight to S26 then S25 without user input.

## Conflict resolve mode

All pages S06–S16 are sub pages of the conflict "main menu", S06 is its landing page.

### S06 Conflict overview (landing page)

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/4 feature/polls → deploy4
 CONFLICT   rebase commit 3 of 4          feature/polls (branch)  ──onto──▶  deploy4 (main)

 Commit    abc123de   [bot] polls: Added timeout.
 Author    Lucky Lucy · 2026-11-20 14:02 CET

 Files of this commit                                         2 ✗ · 2 ✓                 ↓ 3 more
   bot/polls.py ✗             2 hunks conflicting · 3 applied
   tests/test_polls.py ✗      1 hunk conflicting
   ai/prompt.md ✓             auto-merged: deploy4 version + 1 prompt appended
   bot/settings.py ✓          applied cleanly

 ⏎) browse files   o) original commit diff   e) edit message
 C) continue mode   A) abort…   n) continue rebase   ↑↓/PgUp/PgDn) scroll   ?) help
```

- In file counts, `2 hunks conflicting` is red and `3 applied` is green.
- The file list is a read-only summary, unresolved first; it scrolls like S05, `↓ 3 more` shows hidden rows.
- `⏎` opens the file browser in `conflicts` mode.
- Merge variant: header reads `CONFLICT   merge   feature/polls (branch) ──into──▶ deploy4 (main)`, and the commit block is replaced by `Merging 4 commits: c0ffee deadbe abc123 feed42` (`o` shows the combined branch diff).
- Adopted plain git conflict: header `CONFLICT   git rebase (started outside Gait)`, same pages.
- `n) continue rebase` dim while any ✗ remains (pressing it shows the red reason banner), then bold green.

### S07 Original commit diff

What the commit changed back when it was made, including files that already applied.

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/4 feature/polls → deploy4
 abc123de   [bot] polls: Added timeout.                                                file 2 / 4
 Lucky Lucy · 2026-11-20 14:02 CET · parent 77aa11 · 4 files, +31 −6

 ── bot/settings.py ✓ ────────────────────────────────────────── already in working tree ───
  12    POLL_LIMIT = 10
  13  + DEFAULT_TIMEOUT = 60
 ── bot/polls.py ✗ ───────────────────────────────────────────── 2 hunks conflict ──────────
  40    def create_poll(chat_id, question):
  41        poll = Poll(chat_id=chat_id, question=question)
  42  +     poll.timeout = DEFAULT_TIMEOUT
  43        poll.save()
  …
 ←→) prev/next file   F7/⇧F7) next/prev hunk   ↑↓/PgUp/PgDn) scroll
 ⏎) open in diff viewer   h) syntax   esc) back   ?) help
```

- `←→` jump between files (no bracket keys, they need `alt` on a German layout).
- `F7` on the last hunk of a file continues to the first hunk of the next file, `⇧F7` likewise backwards.
- Read-only view, pure `git show` style.

### S08 File browser (unified)

One browser for all file lists, `tab` cycles the modes.
Only modes that apply are shown, e.g. no `worktree` without a second checkout, no `conflicts` outside a conflict.

| Mode | Shows |
| ---- | ----- |
| `conflicts` | changed files of the current conflict that still have ✗ (filtered `diff`) |
| `diff` | all files changed by the current commit/merge (or by the commit opened from S01a, then labeled `commit 9f8e7d`) |
| `staged` | `diff` filtered to staged changes |
| `unstaged` | `diff` filtered to unstaged changes |
| `main checkout` | plain file tree of the main checkout |
| `worktree` | plain file tree of the involved git worktree (current dir, or the one of the merged branch) |

`conflicts` mode, entered from S06:

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/4 feature/polls → deploy4
 [conflicts]  diff  staged  unstaged  main checkout  worktree     ✗ unresolved  ✎ edited  ✓ resolved

 bot/
 •  polls.py ✗                  2/2 hunks open     +18 −4
 tests/test_polls.py ✗          1/1 hunks open     +12 −2
 tab) mode   ↑↓) move   ⏎) open   A) resolve whole file…   E) edit whole file   esc) back   ?) help
```

`main checkout` mode, last visited directory restored:

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/4 feature/polls → deploy4
 conflicts  diff  staged  unstaged  [main checkout]  worktree     ✗ unresolved  ✎ edited  ✓ resolved
 ~/…/DockerTgBot/bot/

   ..
   handlers/
 • polls.py ✎
   settings.py ✓
   __init__.py
   main.py
   migrations/0003/poll_timeout.sql
 tab) mode   ↑↓) move   ⏎) open   ⌫) parent dir   /) filter   E) edit   esc) back   ?) help
```

- Active mode tab: inverted.
- Selected row: `•` plus colored background (blue-grey), the filename keeps its state color.
- File names use the state icon’s color. Unchanged files use normal text. Added counts are green, removed counts are red, and zero counts are gray.
- Single-entry directories collapse into one row: `migrations/0003/poll_timeout.sql`.

### S09 Diff file viewer

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/4 feature/polls → deploy4
 bot/polls.py ✗                                                hunk 1 of 2 open · 3 applied

  38       import time
  39  ✓    from bot.settings import DEFAULT_TIMEOUT                    applied from feature/polls
  40       def create_poll(chat_id, question):
  41           poll = Poll(chat_id=chat_id, question=question)
     ┌─ hunk 1 ── deploy4 (main) ────────────────────────────────────────────────
  42 │ -       poll.save()
  42 │ +       poll.save(commit=True)
     ├─ feature/polls (branch) ──────────────────────────────────────────────────
  42 │ +       poll.timeout = DEFAULT_TIMEOUT
  43 │         poll.save()
     └────────────────────────────────────────────────────────────────────────────
  44           return poll
  45
 ↑↓/F7) hunk   ⏎) resolve…   1) deploy4   2) feature/polls   3) both, deploy4 first
 4) both, feature/polls first   e) edit hunk   A) whole file…   E) edit whole file   h) syntax   PgUp/PgDn) scroll   ?) help
```

- Plain and applied lines are padded so the code starts in the same column as inside the hunk box.
- Down/F7 and Up/Shift+F7 move between hunks. Page Up and Page Down scroll by page. Refer to the resolved-hunk view for the file-boundary prompts.
- `-` lines: red background, `+` lines: green background, inside the hunk box.
- Hunk frame and label of the deploy4 half in blue, the feature/polls half in magenta.
- `✓` auto-applied lines: dim, with a faint green background and the source tag right aligned.
- The current hunk frame is bold, other open hunks thin.
- `A` here means _resolve whole file_, abort is only offered on S06.

### S09a Hunk resolve overlay

`⏎` on a hunk in S09: choose at the top, preview of the result below.

```text
 ┌ Resolve hunk 1 of bot/polls.py ─────────────────────────────────────────────┐
 │    1) take deploy4 (main)                                                   │
 │    2) take feature/polls (branch)                                           │
 │    3) both, deploy4 first                                                   │
 │ •  4) both, feature/polls first                                             │
 │    e) edit lines in editor                                                  │
 │ ── preview ──────────────────────────────────────────────────────────────── │
 │  41      poll = Poll(chat_id=chat_id, question=question)                    │
 │  42  │   poll.timeout = DEFAULT_TIMEOUT                                     │
 │  43  │   poll.save(commit=True)                                             │
 │  44      return poll                                                        │
 └─────────────────────────────────────────────────────────────────────────────┘
  ↑↓) choose   1-4) e pick directly   ⏎) apply   h) syntax   esc) cancel
```

- Preview lines from the deploy4 side get a thin blue left bar, feature/polls lines a magenta one.
- `3`/`4` combine with a smart merge when both sides edit the same line (as above), otherwise they concatenate.

### S10 Hunk after resolving

The same viewer, hunk 1 resolved with `4`, selected.

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/4 feature/polls → deploy4
 bot/polls.py ✓    hunk 1 of 2 · resolved
  41           poll = Poll(chat_id=chat_id, question=question)
     ┌─ hunk 1 ✓ both, feature/polls first ──────────────────────────────────────┐
  42 │         poll.timeout = DEFAULT_TIMEOUT                                    │
  43 │         poll.save(commit=True)                                            │
     └───────────────────────────────────────────────────────────────────────────┘
  44           return poll
 ↑↓/F7/⇧F7) hunk   ⏎) change resolved hunk   u) undo   e) edit hunk   A) whole file…   E) edit whole file   h) syntax   ?) help
```

- Resolved hunks have a thin green frame closed on both sides, an inverted line-number column, and normal code backgrounds. Enter changes the current resolution. Undo reopens the hunk.
- After applying a resolution, select the next open hunk if there is one.
- Moving past a file edge opens a prompt naming the adjacent file. Repeat the direction key or press Enter to confirm. Escape keeps the current hunk. Up at the very first hunk keeps the selection in place.
- At the end of the final file, `Finish resolving` returns to the conflict overview when all hunks are resolved. Otherwise the prompt reports the number of open hunks and offers to jump to the first. Back in the overview, `n) Continue rebase` resumes the operation.

```text
 ┌ Go to next file? ─────────────────────────────────────────────┐
 │                                                               │
 │ Next file: tests/test_polls.py                                │
 │                                                               │
 └───────────────────────────────────────────────────────────────┘
 ↓/F7/⏎) next file   esc) cancel
```

```text
 ┌ Go to previous file? ─────────────────────────────────────────┐
 │                                                               │
 │ Previous file: bot/polls.py                                   │
 │                                                               │
 └───────────────────────────────────────────────────────────────┘
 ↑/⇧F7/⏎) previous file   esc) cancel
```

```text
 ┌ Unresolved hunks ─────────────────────────────────────────────┐
 │                                                               │
 │ 3 hunks still open.                                           │
 │ Return to the first unresolved hunk.                          │
 │                                                               │
 └───────────────────────────────────────────────────────────────┘
 ↓/F7/⏎) go to unresolved hunk   esc) cancel
```

```text
 ┌ Finish resolving? ────────────────────────────────────────────┐
 │                                                               │
 │ All open hunks are resolved.                                  │
 │ Return to the conflict overview.                              │
 │                                                               │
 └───────────────────────────────────────────────────────────────┘
 ↓/F7/⏎) finish resolving   esc) cancel
```

### S11 Whole file picker

`A` in S09 or S08.

```text
 ┌ Resolve whole file: bot/polls.py ───────────────────────────────┐
 │                                                                 │
 │ •  Take whole file from deploy4 (main)                          │
 │    Take whole file from feature/polls (branch)                  │
 │    Edit whole file in editor                                    │
 │                                                                 │
 │  2 open hunks would be decided, 3 applied hunks kept.           │
 └─────────────────────────────────────────────────────────────────┘
  ↑↓) choose   ⏎) apply   esc) cancel
```

- Display the path in the title using the terminal code style.
- The labels never change, only the preselection: `Edit whole file in editor` is preselected once the file is ✎.
- Taking a whole side after manual edits asks via S29 first.

### S12 External editor session (detached editors)

Shown while an excerpt (hunk ±10 lines), the whole file or the commit message is open in an editor that returned right away (`pycharm <path>`, `code`, …).

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/4 feature/polls → deploy4
 Editing  bot/polls.py  lines 32–54  (hunk 1 ± 10 lines)

   editor   pycharm  (returned immediately, watching file for changes)
   excerpt  /var/folders/x1/…/T/gait-8f3a/bot__polls.py__L32-54.py
   links    .git/.gait/tmp/gait-8f3a
            ../DTB-polls/.git/.gait/tmp/gait-8f3a

   ● synced 20:41:07   3 saves mirrored into the working tree
   conflict markers left in excerpt: 1

 ⏎) done, apply & clean up excerpt   r) reopen editor   x) discard edits…   C) switch to continue mode   ?) help
```

- Paths use the terminal code style. The commit-message path opens the editor preview in the HTML viewer.
- `● synced` blinks green briefly on each mirrored save.
- `conflict markers left` yellow while >0, green `none` at 0.
- `^C` here: first press shows `press ^C again within 1 s to quit Gait` in the footer, otherwise ignored.

Terminal editors (`nano`, `vim`, usually `$EDITOR`) take over the terminal, so this page is never visible for them:

- Gait leaves its screen, hands the terminal to the editor, and waits for it to exit.
- The editor runs in the terminal's foreground process group, so `^C`, `^Z`, `^\` etc. reach the editor directly and Gait ignores them meanwhile; nothing has to be relayed.
- Afterwards Gait redraws S09 with a short toast `nano exited, bot/polls.py: 1 conflict marker left`.
- Detection: a known list of terminal editors plus a setting `editor.kind = terminal | detached | auto`.
  `auto` treats an editor that exits within ~1 s without touching the file as detached and switches to this watch page.

### S12a Excerpt file content (inside the editor)

```python
%%%%%%% excerpt of bot/polls.py:32-54 via Gait (PID 4711), this line is not written back
def create_poll(chat_id, question):
    poll = Poll(chat_id=chat_id, question=question)
<<<<<<< deploy4 (main)
    poll.save(commit=True)
||||||| common ancestor 77aa11
    poll.save()
=======
    poll.timeout = DEFAULT_TIMEOUT
    poll.save()
>>>>>>> feature/polls (branch) abc123de
    return poll
%%%%%%% end of excerpt, this line is not written back
```

- Header and footer start at column 0, in the git conflict marker style, and are stripped when mirroring back.
- The excerpt keeps the original file's extension, only for the editor's syntax highlighting.
- The `|||||||` part is git's _diff3_ conflict style: it shows the lines as they were in the common ancestor, the commit both sides started from.
  Here it shows deploy4 changed `save()` to `save(commit=True)` and feature/polls only inserted the timeout line, so "both" is clearly right.

### S13 Commit message & metadata file

Open the message from the conflict overview or the commit preview. This mock shows nano around the message and metadata. `^X Exit` returns to the caller’s edited preview. A detached editor has its own watch screen.

```text
 GNU nano                                                           .git/.gait/commit-msg.txt

%% Rebasing commit №3 abc123deadbeef000010aee123 %%
%% from branch 'feature/polls' onto 'deploy4' %%

%% Edit commit message and/or metadata below %%

[bot] polls: Added timeout.

Polls now close after DEFAULT_TIMEOUT seconds.
# not a comment, part of the original message

| Git Attribute | Value |
| ------------- | ----- |
| Author Name   | `Lucky Lucy` |
| Author Mail   | `m1-mac-2024._.code@luckydonald.de` |
| Author Date   | `2026-11-20 14:02:11 CET` |
| Commit Name   | `Lucky Lucy` |
| Commit Mail   | `m1-mac-2024._.code@luckydonald.de` |
| Commit Date   | `2026-11-28 20:40:59 CET` |

 ^G) Get Help      ^O) WriteOut      ^R) Read File     ^Y) Prev Pg       ^K) Cut Text      ^C) Cur Pos
 ^X) Exit          ^J) Justify       ^W) Where is      ^V) Next Pg       ^U) UnCut Text    ^T) To Spell
```

- `№3` is the commit's position within this rebase.
- No `#` escaping: Gait strips only the leading `%% … %%` lines and the trailing attribute table, and commits the rest verbatim.
- Commit values: original commit's committer if it differs from the author, otherwise `git config user.*` and now.
- Merge variant: the two rebase lines become `%% Merging branch 'feature/polls' into 'deploy4' %%`.

### S14 Commit message preview in TUI

Back in S06 after the file was saved, the commit block shows the pending edit.

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/4 feature/polls → deploy4
 CONFLICT   rebase commit 3 of 4          feature/polls (branch)  ──onto──▶  deploy4 (main)

 Commit    abc123de   [bot] polls: Added timeout.            ✎ message edited
 Author    Lucky Lucy · 2026-11-20 14:02 CET
 Committer Lucky Lucy · 2026-11-28 20:40 CET                 ✎ date changed
```

- `✎` marker and its text label are yellow until the commit is written.

### S16 Repo file viewer

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  REBASE 3/4 feature/polls → deploy4
 bot/main.py   (unchanged in this commit)                                          line 1 / 212

   1  import asyncio
   2  from bot.polls import create_poll
   3
   …
 ↑↓/PgUp/PgDn) scroll   g/G) top/bottom   /) search   h) syntax highlighting
 E) open in editor   d) diff view (if changed)   esc) back   ?) help
```

- `h` toggles syntax highlighting, same key in S07, S09, S09a.
- (S15, the separate repo file browser, is now the `main checkout`/`worktree` mode of S08.)

## `continue` mode

### S17 Switching to continue mode (TUI exit message)

Printed to the normal terminal after the TUI closes.

```text
gait: paused rebase of feature/polls onto deploy4 at commit 3/4 (abc123de).
  unresolved   bot/polls.py         1 hunk
               tests/test_polls.py  1 hunk
  commit msg   .git/.gait/commit-msg.txt   (edit to change message/metadata)
  state        .git/.gait/state.json

Fix the files with any tool, then run:   gait continue
Back to the interactive resolver:        gait resolve
Give up and restore the backup tag:      gait abort
```

- `unresolved` and its file list red.
- Shell commands and paths in code style, sha yellow, branch names in role colors.

### S18 `gait continue` output (non-interactive, AI friendly)

Still conflicted:

```text
$ gait continue
gait: rebase feature/polls → deploy4, commit 3/4 abc123de "[bot] polls: Added timeout."
gait: still unresolved:
  tests/test_polls.py:88  conflict markers present (<<<<<<< deploy4 (main))
gait: fix and run `gait continue` again.
exit code 1
```

Progressing to the next conflict, or done:

```text
$ gait continue
gait: commit 3/4 abc123de resolved and committed as 5e5e5e.
gait: commit 4/4 feed42 ai: updated prompt → ai/prompt.md auto-merged.
gait: fast-forwarded deploy4 9f8e7d → 6f6f6f.
gait: done. Run `gait cleanup feature/polls` or `gait` for the interactive cleanup.
exit code 0
```

- Colors on a TTY:
  - `still unresolved` and its list red.
  - `resolved and committed` line green.
  - shas yellow.
  - `fast-forwarded` line deep blue.
  - `done` green.
  - commands in code style.
- Not a TTY (or `--color=never`): plain text with the same stable `gait:` prefixes, for AI parsing.

### S19 Resume prompt

Starting `gait` (or `gait resolve`) while state exists in `.git/.gait/`.

```text
 ┌ Resumable operation found ──────────────────────────────────────┐
 │                                                                 │
 │  Rebase  feature/polls → deploy4   stopped at 3/4 abc123de      │
 │  paused  2026-11-28 20:44 via continue mode                     │
 │  files changed since pause: bot/polls.py                        │
 │                                                                 │
 │  • Resume in interactive resolver                               │
 │    Run continue check now                                       │
 │    Abort operation (restore bak tag)                            │
 │    Ignore for now                                               │
 └─────────────────────────────────────────────────────────────────┘
  ↑↓) choose   ⏎) select   esc) ignore
```

Without a TTY, no TUI starts; it prints and exits:

```text
$ gait
gait: error: no TTY, the interactive UI can't start.
gait: resumable rebase feature/polls → deploy4, stopped at 3/4 abc123de.
gait: use one of:
  gait continue    check the files and continue
  gait abort       restore bak/feed42e1… and drop the operation
  gait status      show the current state
exit code 2
```

- `error` line red, the rest like S18.

## Commits

### S20 Recent commits

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ worktree DTB-polls  ⎇ feature/polls (branch)
 Recent commits   ⎇ feature/polls ▾                                         / filter   3 selected

   sel  sha     date         author       message
   [x]  feed42  11-28 20:31  Lucky Lucy   ai: updated prompt
 • [x]  abc123  11-20 14:02  Lucky Lucy   [bot] polls: Added timeout.
   [x]  deadbe  11-19 18:10  Lucky Lucy   ai: updated prompt
   [ ]  c0ffee  11-19 17:55  Lucky Lucy   [bot] polls: Added poll model.
  ── deploy4 (main) ─────────────────────────────────────────────────────────────────
   [ ]  9f8e7d  11-27 09:12  Lucky Lucy   [bot] Fixed /start for groups.
 ␣) select   R) rename selected   P) cherry-pick selected…   O) cherry-pick to other repo…
 ⏎) details   b) branch   /) filter   esc) back   ?) help
```

- The `── deploy4 (main) ──` separator marks where the branch forks off, commits below are dim.
- Pushed commits show a dim `⇡` after the sha (relevant for the rename warning in S21).
- `⏎) details` and back keeps the selection, scroll and filter (general rule).

### S20a Commits with a merge commit

A history containing merges, e.g. `deploy4` with an earlier base/base merge.

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  ⎇ deploy4 (main)
 Recent commits   ⎇ deploy4 ▾                                                          0 selected

   sel  sha       date         message
   [ ]  9f8e7d    11-27 09:12  [bot] Fixed /start for groups.
 • [ ]  ▾ 4d4d4d  11-02 10:15  Merge branch 'base/base' into deploy4          12 commits from base/base
   [ ]  │ e737db2 11-01 22:10  [base] ai/skills/loop-todo-codex: Added a skill.
   [ ]  │ 1f0f536 10-30 19:44  [base] bak-push: Also parse `bak-`.
   [ ]  │ … 10 more
   [ ]  ▸ 3e3e3e  10-12 08:00  Merge branch 'base/base' into deploy4          5 commits from base/base
   [ ]  2f2f2f    10-11 17:21  [bot] Added /help.
 ←→) collapse/expand merge   ␣) select   P) cherry-pick…   O) to other repo…   ⏎) details   esc) back   ?) help
```

- Merge commits are dim, like the commits below the fork separator.
- Expanding shows the commits that merge brought in (since the previous merge of that branch), with a `│` guide in the merged branch's color (magenta).
- `… 10 more` expands on `⏎`.

### S21 Batch rename

`R` opens this file in the editor (S12 session), then the preview.

```commit-rename.txt
%% Rename 3 commits on 'feature/polls'. Edit messages, keep the `== sha ==` lines. %%

== feed42 ==
ai: updated prompt

== abc123 ==
[bot] polls: Added timeout.

Polls now close after DEFAULT_TIMEOUT seconds.

== deadbe ==
ai: updated prompt
```

```text
 Rename 2 of 3 commits on feature/polls

   abc123  [bot] polls: Added timeout.
        →  [bot] polls: Added a poll timeout.
   deadbe  ai: updated prompt
        →  ai: Run: Added polls.
   feed42  unchanged

   ✓ backup tag bak/feed42e1… first
   ! abc123 is pushed to origin, a force-push is needed afterwards
 ⏎) rewrite…   e) edit again   esc) cancel
```

- Old message dim, new message bold.
- `⏎` goes through S29 when pushed commits are involved.

### S22 Cherry-pick

```text
 ┌ Cherry-pick 2 commits ─────────────────────────────────────────────────────┐
 │ • Onto     deploy4 (main)                                                  │
 │                                                                            │
 │   Order    1  c0ffee  [bot] polls: Added poll model.                       │
 │            2  abc123  [bot] polls: Added timeout.                          │
 │                                                                            │
 │   On conflicts  (•) direct editor  ( ) continue mode                       │
 │   ➤ Start cherry-pick                                                      │
 └────────────────────────────────────────────────────────────────────────────┘
 ↑↓) move   ⏎) change destination   e) change destination   ⇧↑↓) reorder   ←→) conflict mode   esc) cancel
```

- Select the destination row to change it with Enter or `e`. Select `➤ Start cherry-pick` and press Enter to start. The footer follows the selection.
- Runs through S05 (titled `CHERRY-PICK 1/2`) and S06 on conflicts, roles: `feature/polls (branch)` and `deploy4 (main)`, or `(dest.)` for any other target.

### S22a Cherry-pick to other repo

`O` in S20/S20a: applies the selected commits as patches to a branch of another repository.
`base/base` is just the most common target, the action is generic.

```text
 ┌ Cherry-pick 2 commits to another repo ─────────────────────────────────────┐
 │ • target   base/base   remote 'base' of this repo                          │
 │            ~/Documents/programming/base   local path, last used            │
 │            + other path or URL…                                            │
 │   branch   base (dest.)                                                    │
 │   Apply as patches, authorship and dates kept                              │
 │                                                                            │
 │   Order    1  abc123  [bot] polls: Added timeout.                          │
 │            2  7e7e7e  bak-push: Allow a tag argument.                      │
 │   Afterwards   (•) ask to push   ( ) keep as local branch only             │
 │   On conflicts  (•) direct editor  ( ) continue mode                       │
 │   ➤ Start cherry-pick                                                      │
 └────────────────────────────────────────────────────────────────────────────┘
 ↑↓) move   ⏎) choose remote   e) choose remote   ⇧↑↓) reorder   ←→) conflict mode   esc) cancel
```

- Targets include this repo’s remotes, recently used local paths, and other paths or URLs. Enter and `e` act on the selected editable row. The path row opens the picker, and `➤ Start cherry-pick` starts with Enter.
- Remote targets are applied in a temporary worktree of that remote branch, then pushed after confirmation.
- Local paths are applied in that repo's checkout of the chosen branch, which needs a clean working tree (else the red reason banner).
- Paths missing in the target repo show up as conflicts in S06, where the title bar shows the target repo instead of the current one.
- Roles: `feature/polls (branch)` as the source, the target branch as `(dest.)`.

## Fetch & pull

### S23 Fetch all

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  FETCH
 git fetch --all

 • ✓ origin   3 new commits on deploy4, new branch feature/rss
   ✓ base     base/base 1f0f536 → e737db2
   ✗ empty    could not resolve host

 ↑↓) move   ⏎) show changes / error   r) raw output   p) pull now   esc) back   ?) help
```

- `⏎` on a remote with changes: S23a.
- `⏎` on a failed remote: an overlay with the whole error output.
- `p` while impossible (e.g. dirty tree) shows the red reason banner instead of doing nothing.

### S23a Fetched changes of a remote

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  FETCH
 origin: fetched changes

 • deploy4          3 new commits   9f8e7d → 7a7a7a
   feature/rss      new branch      2 commits
 ↑↓) move   ⏎) commits   esc) back   ?) help
```

- `⏎` leads into the usual S01a chain: commit list (only the new commits), commit details, changed files.

### S24 Pull

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  ⎇ deploy4 (main)
 git pull   origin/deploy4 → deploy4

   incoming   3 commits    7a7a7a  [bot] Added /rss.
                           6b6b6b  ai: updated prompt
                           5c5c5c  [bot] rss: Fixed feed parsing.
   local      1 commit not on origin   9f8e7d  [bot] Fixed /start for groups.

 • Rebase local commits onto origin/deploy4
   Merge origin/deploy4
   Fast-forward only

   ai/prompt.md auto-resolve applies, other conflicts go to the conflict resolve mode.
 ! Fast-forward only is not possible: deploy4 and origin/deploy4 diverged (1 local, 3 incoming).
 ⏎) pull   ↑↓) strategy   esc) cancel   ?) help
```

- Impossible options dim, choosing one shows the red reason banner (as in the mock).
- Roles in conflict mode: `origin/deploy4 (main)` and `deploy4 (branch)` for the local commits.

## Cleanup & results

### S25 Branch cleanup

Only reached after a successful merge/rebase, one confirmation per step.

```text
 Gait  ~/…/Python/DockerTgBot  ⌂ main checkout  ⎇ deploy4 (main)  paseo ✓
 Branch cleanup   feature/polls  (fully merged into deploy4 ✓)

 • 1/4  Archive paseo workspace "polls"
        Its 2 agents get stopped, chat history stays and the workspace can be restored in paseo.

   2/4  Remove git worktree ../DTB-polls
        Deletes the directory. Clean, no untracked files, nothing is lost.
   3/4  Delete branch feature/polls
        Local branch only, all commits are in deploy4, the bak/feed42e1… tag stays.
   4/4  Remove .git/.gait/ state of this operation
        Excerpts, symlinks in .git/.gait/tmp/, commit-msg.txt, state.json.
 ⏎/y) archive   n) skip   q) stop cleanup
```

- Enter and `y` perform the current cleanup step and advance to the next one. The footer names the current action. `n` skips that step.
- Done steps get ✓ green / `skipped` dim, the active step is bold.
- Steps that don't apply (no paseo, no worktree) are listed dim with the reason, not asked.
- A dirty worktree turns step 2 red: `! 2 untracked files would be deleted: …`, and `y` goes through S29.

### S26 Result summary

```text
 ┌ Done ───────────────────────────────────────────────────────────┐
 │                                                                 │
 │  ✓ feature/polls rebased onto deploy4 (4 commits)               │
 │  ✓ deploy4 fast-forwarded 9f8e7d → 6f6f6f                       │
 │  ✓ ai/prompt.md auto-merged in 2 commits                        │
 │  ✓ 1 conflict resolved manually (abc123de)                      │
 │  ✓ backup: bak/feed42e1…                                        │
 │                                                                 │
 └─────────────────────────────────────────────────────────────────┘
  ⏎) continue to cleanup   p) push deploy4   esc) menu
```

- Mark completed actions with `✓`. Show `⟳` while an action is still running.
- Failure/abort variant: red frame, `✗ rebase aborted, feature/polls restored from bak/feed42e1…`, no cleanup option.

### S27 Help overlay

```text
 ┌ Keys ───────────────────────────────────────────────────────────┐
 │  global       ?) help     esc) back     q) quit                 │
 │  lists        ↑↓) 3 lines   PgUp/PgDn) page   End) follow       │
 │               ␣) select    /) filter    tab) mode               │
 │  diff viewer  ↑↓/F7/⇧F7   next) / previous hunk                 │
 │               ⏎) resolve…   1) main side   2) branch side       │
 │               3) both, main first   4) both, branch first       │
 │               e) edit hunk   E) edit whole file   A) whole file │
 │               u) undo   h) syntax highlighting                  │
 │  conflict     n) continue operation    C) continue mode         │
 │               e) commit message        A) abort                 │
 │  progress     ␣) pause    C) pause + continue mode              │
 │  path picker  tab) complete   ⏎) take   ⇧⏎) submit              │
 └─────────────────────────────────────────────────────────────────┘
  esc) close
```

- Labels `main side` / `branch side` are replaced with the actual branch names when opened during an operation.

### S28 Abort confirmation

An instance of S29 (see there).

## Deliverable: interactive HTML viewer

After approval, implement a single self-contained `ai/mocks/tui-mocks.html` (no build step, opens from disk):

- Each screen renders as one `<pre>` from ANSI mock text. Use explicit footer boundaries in the source so a dialog can replace the parent shortcuts. In the viewer, screen IDs appear in headings, the index and hashes.
- A small built-in SGR parser turns the escape codes into styled spans (colors, bold, dim, inverse, underline are all that's needed), so no CDN or library is required.
- Toolbar toggles:
  - **all screens** (default): every screen below each other with its S-number and headline.
  - **interactive**: one screen at a time, keys from its footer navigate to the target screens (e.g. `⏎` in S06 → S08, `esc` back), overlays drawn over the dimmed parent.
  - **`--color=always` / `--color=never`**: never strips the escape codes.
  - **interactive TTY / no TTY**: switches screens that differ without a TTY (S18 colors, S19 error output).
- Interactive navigation writes the screen id as URL anchor (`#S06`), so `history.back()` and reloads work.
- Variants mentioned only as notes (merge variant of S06, adopted git conflict, paused S05, …) get their own `<pre>` where cheap, otherwise stay as notes.

## Open points

- **Rebase onto base/base after an earlier merge of it (S04):**
  A plain rebase drops the old merge commit, so its conflict resolutions get lost and the same conflicts come back, spread over your own commits.
  Git's `rerere` can be trained from existing merge commits (`contrib/rerere-train.sh`) and then reuses a recorded resolution when the exact same conflict reappears.
  During a rebase conflicts are usually cut per commit instead of per merge, so many won't match.
  Recommendation: keep merge recommended, rebase grey behind S29, optionally train rerere before such a rebase as a best-effort helper.

## Verification

- Every view named in `ai/initial.md` has a mock: main menu (S01, S01a), worktrees + paseo (S02), rebase/merge (S03, S05a, S05), base/base (S04), commits/rename/cherry-pick (S20–S22a), fetch/pull (S23–S24), conflict landing, commit detail, file browser/viewer, diff viewer, editor, commit message (S06–S16), continue mode (S17–S19), cleanup (S25), dialogs (S29, S30).
- Open the HTML viewer from disk. Check box alignment, valid screen links, readable colors, and the color and TTY toggles.
- Exercise the setup pickers, commit preview, nano exit, cherry-pick, and cleanup. Walk both diff boundaries, check undo and the unresolved guard, then finish resolving and resume the operation. Check confirmation wrapping, Escape, and reload.
