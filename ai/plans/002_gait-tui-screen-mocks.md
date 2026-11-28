# Gait: TUI screen mocks

## Context

`ai/initial.md` describes Gait, a standalone TUI that replaces PyCharm for merging, rebasing and conflict resolution.
Before any implementation, we want a visual agreement on every screen the spec mentions.
This plan is that deliverable: one text mock per screen/view, with styling notes underneath where plain text can't express it.
No code, no library choice.

After approval, the only action is to save this plan into the repo as `ai/plans/tui-mocks.md` and commit it per `/commit-with-lplp-style`.

## Conventions used in all mocks

- Example repo: `~/Documents/programming/Python/DockerTgBot`, main branch `deploy4`, feature branch `feature/polls`.
- Wording rule from the spec: never "ours/theirs" or "mine/theirs".
  The UI always names the real branches, with a role tag: `deploy4 (main)` and `feature/polls (feature)`.
- The git term for a diff block is **hunk**, used throughout.
- Colors stay consistent across screens:
  - main branch name/side: **blue**.
  - feature branch name/side: **magenta**.
  - added lines: green background, removed lines: red background.
  - ✓ green, ✗ red, ⟳ yellow, dimmed text = already applied / not relevant.
- Key hints in the footer are always the active keys of the current screen.
- `[?]` opens the help overlay (S27) on every screen, `esc` goes back one page, `q` quits (asks if an operation is in progress).

### S00 Common chrome

```text
 Gait  ~/…/Python/DockerTgBot  ⎇ deploy4 (main)  ↑0 ↓3 origin/deploy4  paseo ✓            [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
                                                                                                    
                                       …screen body…                                                
                                                                                                    
────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ move   ⏎ open   space select   esc back   q quit
```

- Title bar: inverted (light on dark grey), `Gait` bold.
- `paseo ✓` green when detected, `paseo –` dim grey when not found.
- During an operation the title bar gets a yellow segment, e.g. `REBASE 3/4 feature/polls → deploy4`.

## Main menu

### S01 Dashboard (start screen)

`gait` or `gait <path>` opens this.

```text
 Gait  ~/…/Python/DockerTgBot  ⎇ deploy4 (main)  ↑0 ↓3 origin/deploy4  paseo ✓            [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 ! Unfinished rebase: feature/polls onto deploy4, stopped at 3/4 (abc123de).   ⏎ resume   A abort  
────────────────────────────────────────────────────────────────────────────────────────────────────
 Worktrees / workspaces                         │ Recent commits on deploy4                          
 ▸ deploy4          (main)    .                 │  9f8e7d  11-27  [bot] Fixed /start for groups.     
   feature/polls    ↑4 ↓3     ../DTB-polls      │  1a2b3c  11-26  ai: updated prompt                 
   fix/login        ↑1 ↓0  ✗  ../DTB-login      │  7c7c7c  11-26  [base] mcp: Updated bugsink.       
   base/base        remote    –                 │  …                                                 
                                                │                                                    
 Actions                                        │                                                    
  r  Rebase + fast-forward a branch into main   │                                                    
  m  Merge a branch into main                   │                                                    
  b  Merge in / rebase onto base/base           │                                                    
  c  Recent commits (rename, cherry-pick)       │                                                    
  w  Worktrees & paseo workspaces               │                                                    
  f  git fetch --all                            │                                                    
  p  git pull                                   │                                                    
────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ move   ⏎ branch actions   r m b c w f p   tab switch pane   q quit
```

- The `!` banner only exists when `.git/.gait/` holds resumable state; yellow background.
- `↑4 ↓3` = ahead/behind the main branch, `✗` red = dirty worktree.
- Selected row: bold with `▸`, background highlight.
- Main branch detection order is shown on hover in S03, not here.

### S02 Worktrees & paseo workspaces

```text
 Gait  ~/…/Python/DockerTgBot  ⎇ deploy4 (main)  paseo ✓                                  [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 Worktrees & workspaces                                                                             
                                                                                                    
   branch          path              vs deploy4  state    paseo workspace       agents              
 ▸ deploy4         .                 –           clean    DockerTgBot           1 idle              
   feature/polls   ../DTB-polls      ↑4 ↓3       clean    polls                 2 running           
   fix/login       ../DTB-login      ↑1 ↓0       ✗ dirty  login-fix             –                   
   –               –                 –           –        experiment (no wt)    1 idle              
                                                                                                    
 feature/polls                                                                                      
   last commit  feed42  11-28 20:31  ai: updated prompt                                             
   paseo        workspace "polls", created 11-27, 2 agents running                                  
────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ move   r rebase+ff   m merge   P cherry-pick from   x cleanup   ⏎ commits   esc back
```

- Without paseo, the `paseo workspace` and `agents` columns are hidden and a dim line reads `paseo not found in $PATH, workspace integration disabled`.
- Rows for paseo workspaces without a git worktree are italic.
- `2 running` yellow: a warning that rebasing under running agents is risky, repeated in S03.

## Rebase + FF / Merge

### S03 Operation setup

Same screen for `r` (rebase+ff) and `m` (merge), only the steps list differs.

```text
 Gait  ~/…/Python/DockerTgBot  ⎇ deploy4 (main)  paseo ✓                                  [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 Rebase + fast-forward                                                       tab: switch to Merge   
                                                                                                    
   Branch to merge (feature)   ▸ feature/polls          ⏎ change                                    
   Main branch (target)          deploy4                ⏎ change   detected: deploy4 › mane › main  
   Target tip                    deploy4 @ 9f8e7d   ! 3 behind origin/deploy4   f fetch & pull first
                                                                                                    
 Steps                                                                                              
   1  Backup tag     bak/feature/polls/…  via scripts/tag_backup.py                                 
   2  Rebase         4 commits of feature/polls onto deploy4                                        
                     ai/prompt.md: auto-resolve (deploy4 version + appended prompts)                
   3  Fast-forward   move deploy4 to the rebased feature/polls tip (ff-only, nothing dropped)       
   4  Cleanup        asks per step (S25)                                                            
                                                                                                    
 On conflicts   (•) direct editor in Gait     ( ) exit, fix, `gait continue`                        
                                                                                                    
 ! paseo workspace "polls" has 2 running agents.                                                    
────────────────────────────────────────────────────────────────────────────────────────────────────
 ⏎ start   tab rebase/merge   ←→ conflict mode   f fetch   esc cancel
```

- Merge variant replaces steps 2–3 with `2  Merge  feature/polls into deploy4 (one merge commit, ai/prompt.md auto-resolve)`.
- Branch names in their role colors (blue main, magenta feature).
- `!` lines yellow.

### S04 base/base direction picker

Opened by `b` in S01.

```text
 ┌ base/base ──────────────────────────────────────────────────┐
 │  base/base @ e737db2   12 commits not in deploy4            │
 │                                                             │
 │  ▸ Merge base/base into deploy4                             │
 │    Rebase deploy4 onto base/base                            │
 │                                                             │
 │  ⏎ continue to setup (S03)        esc cancel                │
 └─────────────────────────────────────────────────────────────┘
```

- Modal over the dimmed S01.
- In the following S03 the roles are: `base/base (feature)` merged into `deploy4 (main)`.

### S05 Progress

```text
 Gait  ~/…/Python/DockerTgBot  ⎇ (rebasing)  REBASE 3/4 feature/polls → deploy4            [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 Rebasing feature/polls onto deploy4                                                    3 / 4       
                                                                                                    
  ✓  backup tag   bak/feature/polls/…                                                               
  ✓  1/4  c0ffee  [bot] polls: Added poll model.                                                    
  ✓  2/4  deadbe  ai: updated prompt              ai/prompt.md auto-merged, 14 lines appended       
  ⟳  3/4  abc123  [bot] polls: Added timeout.     2 files with conflicts → conflict resolve mode    
     4/4  feed42  ai: updated prompt                                                                
                                                                                                    
  then:  fast-forward deploy4 → cleanup                                                             
────────────────────────────────────────────────────────────────────────────────────────────────────
 ⏎ resolve now   C switch to continue mode   A abort (restore from bak tag)
```

- Auto-merged notes in dim green, conflict note in red.
- On a clean run this screen goes straight to S26 then S25 without user input.

## Conflict resolve mode

All pages S06–S16 are sub pages of the conflict "main menu", S06 is its landing page.

### S06 Conflict overview (landing page)

```text
 Gait  ~/…/Python/DockerTgBot  ⎇ (rebasing)  REBASE 3/4 feature/polls → deploy4            [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 CONFLICT   rebase commit 3 of 4          feature/polls (feature)  ──onto──▶  deploy4 (main)        
                                                                                                    
 Commit    abc123de   [bot] polls: Added timeout.                                                   
 Author    Lucky Lucy · 2026-11-20 14:02 CET                                                        
                                                                                                    
 Files of this commit                                                                               
  ✗  bot/polls.py            2 hunks conflicting · 3 applied                                        
  ✗  tests/test_polls.py     1 hunk conflicting                                                     
  ✓  ai/prompt.md            auto-merged: deploy4 version + 1 prompt appended                       
  ✓  bot/settings.py         applied cleanly                                                        
                                                                                                    
 Pages                                                                                              
  d  Diff file browser (S08)            o  Original commit diff (S07)                               
  e  Repo file browser (S15)            M  Edit commit message & metadata (S13)                     
  C  Switch to continue mode (S17)      A  Abort                                                    
────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ move   ⏎ open file   d o e M C A   n continue rebase (disabled: 3 hunks left)
```

- Merge variant: header reads `CONFLICT   merge   feature/polls (feature) ──into──▶ deploy4 (main)`, and the commit block is replaced by `Merging 4 commits: c0ffee deadbe abc123 feed42` (o shows the combined branch diff).
- `n continue` greyed out until no ✗ remains, then bold green.

### S07 Original commit diff

What the commit changed back when it was made, including files that already applied.

```text
 Gait  ~/…/Python/DockerTgBot  REBASE 3/4 feature/polls → deploy4                         [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 abc123de   [bot] polls: Added timeout.                                                             
 Lucky Lucy · 2026-11-20 14:02 CET · parent 77aa11 · 4 files, +31 −6                                
                                                                                                    
 ── bot/settings.py ─────────────────────────────────────────── ✓ already in working tree ───       
  12    POLL_LIMIT = 10                                                                             
  13  + DEFAULT_TIMEOUT = 60                                                                        
 ── bot/polls.py ────────────────────────────────────────────── ✗ 2 hunks conflict ──────────       
  40    def create_poll(chat_id, question):                                                         
  41        poll = Poll(chat_id=chat_id, question=question)                                         
  42  +     poll.timeout = DEFAULT_TIMEOUT                                                          
  43        poll.save()                                                                             
  …                                                                                                 
────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ scroll   ]/[ next/prev file   ⏎ open file in diff viewer   esc back
```

- File header status colored: ✓ green, ✗ red.
- Read-only view, pure `git show` style.

### S08 Diff file browser

```text
 Gait  ~/…/Python/DockerTgBot  REBASE 3/4 feature/polls → deploy4                         [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 Changed files                                               2 unresolved · 2 resolved             
                                                                                                    
 ▾ bot/                                                                                             
   ▸ ✗ polls.py               2/2 hunks open     +18 −4                                             
     ✓ settings.py            clean              +1                                                 
 ▾ tests/                                                                                           
     ✗ test_polls.py          1/1 hunks open     +12 −2                                             
 ▾ ai/                                                                                              
     ✓ prompt.md              auto-merged        +14                                                
────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ move   ⏎ open (S09)   ←→ fold   u show unresolved only   E edit full file   esc back
```

### S09 Diff file viewer

```text
 Gait  ~/…/Python/DockerTgBot  REBASE 3/4 feature/polls → deploy4                         [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 bot/polls.py                                       hunk 1 of 2 open · 3 applied · F7 next ⇧F7 prev 
                                                                                                    
  38  import time                                                                                   
  39  ✓ from bot.settings import DEFAULT_TIMEOUT                       applied from feature/polls   
  40  def create_poll(chat_id, question):                                                           
  41      poll = Poll(chat_id=chat_id, question=question)                                           
     ┌─ hunk 1 ── deploy4 (main) ────────────────────────────────────────────────                   
  42 │-     poll.save()                                                                             
  42 │+     poll.save(commit=True)                                                                  
     ├─ feature/polls (feature) ─────────────────────────────────────────────────                   
  42 │+     poll.timeout = DEFAULT_TIMEOUT                                                          
  43 │      poll.save()                                                                             
     └─ 1 take deploy4   2 take feature/polls   3 both, deploy4 first   4 both, feature first   e edit
  44      return poll                                                                               
  45                                                                                                
────────────────────────────────────────────────────────────────────────────────────────────────────
 F7/⇧F7 hunk   1-4 resolve hunk   e edit hunk   W whole file…   E edit full file   esc back
```

- Normal lines: no background.
- `-` lines: red background, `+` lines: green background, inside the hunk box.
- Hunk frame and label of the deploy4 half in blue, the feature/polls half in magenta.
- `✓` auto-applied lines: dim, with a faint green background and the source tag right aligned.
- The current hunk frame is bold, other open hunks thin.

### S10 Hunk after resolving

The same viewer, hunk 1 resolved with `4`.

```text
  41      poll = Poll(chat_id=chat_id, question=question)                                           
     ┌─ hunk 1 ✓ both, feature/polls first ─────────────────────── e edit · u undo ──               
  42 │      poll.timeout = DEFAULT_TIMEOUT                                                          
  43 │      poll.save(commit=True)                                                                  
     └───────────────────────────────────────────────────────────────────────────────               
  44      return poll                                                                               
```

- Resolved hunk frame turns green and thin, content without diff backgrounds.
- `e edit` stays available on resolved hunks (spec: custom choice becomes "edit" once changed).
- The cursor auto-jumps to the next open hunk (F7 behavior).

### S11 Whole file picker

`W` in S09 or S08.

```text
 ┌ Resolve whole file: bot/polls.py ───────────────────────────────┐
 │                                                                 │
 │  ▸ Take whole file from deploy4 (main)                          │
 │    Take whole file from feature/polls (feature)                 │
 │    Edit full file in editor (S12)                               │
 │                                                                 │
 │  2 open hunks would be decided, 3 applied hunks kept.           │
 │  ⏎ apply      esc cancel                                        │
 └─────────────────────────────────────────────────────────────────┘
```

- When the file was already changed, the third entry reads `Edit full file in editor` and is preselected.

### S12 External editor session

Shown while an excerpt (hunk ±10 lines), the full file or the commit message is open in an editor.

```text
 Gait  ~/…/Python/DockerTgBot  REBASE 3/4 feature/polls → deploy4                         [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 Editing  bot/polls.py  lines 32–54  (hunk 1 ± 10 lines)                                            
                                                                                                    
   editor   pycharm  (returned immediately, watching file for changes)                              
   excerpt  /var/folders/x1/…/T/gait-8f3a/bot__polls.py__L32-54.py                                  
   links    .git/.gait/tmp/gait-8f3a                                                                
            ../DTB-polls/.git/.gait/tmp/gait-8f3a                                                   
                                                                                                    
   ● synced 20:41:07   3 saves mirrored into the working tree                                       
   conflict markers left in excerpt: 1                                                              
                                                                                                    
────────────────────────────────────────────────────────────────────────────────────────────────────
 ⏎ done, apply & clean up excerpt   r reopen editor   x discard edits   C switch to continue mode
```

- Blocking editor variant (`nano`, `$EDITOR`): line 2 reads `editor   nano  (waiting for it to exit…)`, no sync line, the screen returns to S09 when the editor exits.
- `● synced` blinks green briefly on each mirrored save.
- `conflict markers left` yellow while >0, green `none` at 0.

### S12a Excerpt file content (inside the editor)

```python
    # bot__polls.py__L32-54.py, lines 32–41 are plain context
def create_poll(chat_id, question):
    poll = Poll(chat_id=chat_id, question=question)
<<<<<<< deploy4 (main)
    poll.save(commit=True)
||||||| common ancestor 77aa11
    poll.save()
=======
    poll.timeout = DEFAULT_TIMEOUT
    poll.save()
>>>>>>> feature/polls (feature) abc123de
    return poll
```

- No Gait header inside the excerpt (the first line above is only an annotation of this mock), as it mirrors 1:1 into the real file.
- Markers name the branches with role tags, plus the diff3 ancestor section.

### S13 Commit message & metadata file

`M` in S06 opens this in the editor, then shows S12 with `Editing  commit message of abc123de`.

```commit-msg.txt
Rebasing commit №3 abc123deadbeef000010aee123 from branch 'feature/polls' onto 'deploy4' %%
%% Edit message and/or metadata below %%

[bot] polls: Added timeout.

Polls now close after DEFAULT_TIMEOUT seconds.
\# not a comment, part of the original message


| Git Attribute | Value |
| ------------- | ----- |
| Author Name   | `Lucky Lucy` |
| Author Mail   | `m1-mac-2024._.code@luckydonald.de` |
| Author Date   | `2026-11-20 14:02:11 CET` |
| Commit Name   | `Lucky Lucy` |
| Commit Mail   | `m1-mac-2024._.code@luckydonald.de` |
| Commit Date   | `2026-11-28 20:40:59 CET` |
```

- `№3` is the commit's position within this rebase.
- Lines starting with `#` in the original message are escaped as `\#` (assumed reading of the spec's "escaped, i.e. `#`").
- Commit values: original commit's committer if it differs from the author, otherwise `git config user.*` and now.
- Merge variant first line: `Merging branch 'feature/polls' into 'deploy4' %%`.

### S14 Commit message preview in TUI

Back in S06 after the file was saved, the commit block shows the pending edit.

```text
 Commit    abc123de   [bot] polls: Added timeout.            ✎ message edited                       
 Author    Lucky Lucy · 2026-11-20 14:02 CET                                                        
 Committer Lucky Lucy · 2026-11-28 20:40 CET                 ✎ date changed                         
```

- `✎` markers yellow until the commit is written.

### S15 Repo file browser

```text
 Gait  ~/…/Python/DockerTgBot  REBASE 3/4 feature/polls → deploy4                         [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 Files   ~/…/DockerTgBot/bot/                                       (last dir from previous visit)  
                                                                                                    
   ..                                                                                               
   handlers/                                                                                        
 ▸ ✗ polls.py                                                                                       
   ✓ settings.py                                                                                    
     __init__.py                                                                                    
     main.py                                                                                        
────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ move   ⏎ open (S16)   ⌫ parent dir   / filter   E open in editor   esc back
```

- Changed files carry their ✓/✗ marker, unchanged files are plain.

### S16 Repo file viewer

```text
 Gait  ~/…/Python/DockerTgBot  REBASE 3/4 feature/polls → deploy4                         [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 bot/main.py   (unchanged in this commit)                                          line 1 / 212     
                                                                                                    
   1  import asyncio                                                                                
   2  from bot.polls import create_poll                                                             
   3                                                                                                
   …                                                                                                
────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ scroll   g/G top/bottom   / search   E open in editor   d diff view (if changed)   esc back
```

- Syntax highlighting if available, otherwise plain.
- For changed files, `d` switches to S09.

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

- Plain text, no colors when stdout is not a TTY, stable prefixes for AI parsing.

### S19 Resume prompt

Starting `gait` (or `gait resolve`) while state exists in `.git/.gait/`.

```text
 ┌ Resumable operation found ──────────────────────────────────────┐
 │                                                                 │
 │  Rebase  feature/polls → deploy4   stopped at 3/4 abc123de      │
 │  paused  2026-11-28 20:44 via continue mode                     │
 │  files changed since pause: bot/polls.py                        │
 │                                                                 │
 │  ▸ Resume in interactive resolver                               │
 │    Run continue check now                                       │
 │    Abort operation (restore bak tag)                            │
 │    Ignore for now                                               │
 └─────────────────────────────────────────────────────────────────┘
```

## Commits

### S20 Recent commits

```text
 Gait  ~/…/Python/DockerTgBot  ⎇ feature/polls                                            [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 Recent commits   ⎇ feature/polls ▾                                         / filter   3 selected   
                                                                                                    
   sel  sha     date         author       message                                                   
   [x]  feed42  11-28 20:31  Lucky Lucy   ai: updated prompt                                        
 ▸ [x]  abc123  11-20 14:02  Lucky Lucy   [bot] polls: Added timeout.                               
   [x]  deadbe  11-19 18:10  Lucky Lucy   ai: updated prompt                                        
   [ ]  c0ffee  11-19 17:55  Lucky Lucy   [bot] polls: Added poll model.                            
  ── deploy4 (main) ─────────────────────────────────────────────────────────────────               
   [ ]  9f8e7d  11-27 09:12  Lucky Lucy   [bot] Fixed /start for groups.                            
────────────────────────────────────────────────────────────────────────────────────────────────────
 space select   R rename selected   P cherry-pick selected…   ⏎ details (S07 style)   b branch   esc
```

- The `── deploy4 (main) ──` separator marks where the branch forks off, commits below are dim.
- Pushed commits show a dim `⇡` after the sha (relevant for the rename warning in S21).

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
                                                                                                    
   ✓ backup tag bak/feature/polls/… first                                                           
   ! abc123 is pushed to origin, a force-push is needed afterwards                                  
                                                                                                    
 ⏎ rewrite   e edit again   esc cancel                                                              
```

- Old message dim, new message bold.

### S22 Cherry-pick

```text
 ┌ Cherry-pick 2 commits ──────────────────────────────────────────┐
 │                                                                 │
 │  onto     ▸ deploy4 (main)                       ⏎ change       │
 │                                                                 │
 │  order    1  c0ffee  [bot] polls: Added poll model.             │
 │           2  abc123  [bot] polls: Added timeout.   ⇧↑↓ reorder  │
 │                                                                 │
 │  On conflicts  (•) direct editor   ( ) continue mode            │
 │  ⏎ start      esc cancel                                        │
 └─────────────────────────────────────────────────────────────────┘
```

- Runs through S05 (titled `CHERRY-PICK 1/2`) and S06 on conflicts, roles: `feature/polls (picked from)` and `deploy4 (target)`.

## Fetch & pull

### S23 Fetch all

```text
 Gait  ~/…/Python/DockerTgBot  FETCH                                                       [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 git fetch --all                                                                                    
                                                                                                    
   ✓ origin   3 new commits on deploy4, new branch feature/rss                                      
   ✓ base     base/base 1f0f536 → e737db2                                                           
   ✗ empty    could not resolve host                                                                
                                                                                                    
 ▸ raw output                                                                                       
────────────────────────────────────────────────────────────────────────────────────────────────────
 ⏎ toggle raw output   p pull now   esc back
```

### S24 Pull

```text
 Gait  ~/…/Python/DockerTgBot  ⎇ deploy4 (main)                                           [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 git pull   origin/deploy4 → deploy4                                                                
                                                                                                    
   incoming   3 commits    7a7a7a  [bot] Added /rss.                                                
                           6b6b6b  ai: updated prompt                                               
                           5c5c5c  [bot] rss: Fixed feed parsing.                                   
   local      1 commit not on origin   9f8e7d  [bot] Fixed /start for groups.                       
                                                                                                    
   ▸ Rebase local commits onto origin/deploy4                                                       
     Merge origin/deploy4                                                                           
     Fast-forward only (not possible, branches diverged)                                            
                                                                                                    
   ai/prompt.md auto-resolve applies, other conflicts go to the conflict resolve mode.              
────────────────────────────────────────────────────────────────────────────────────────────────────
 ⏎ pull   ↑↓ strategy   esc cancel
```

- Impossible options dim.
- Roles in conflict mode: `origin/deploy4 (main)` and `deploy4 (local)`.

## Cleanup & results

### S25 Branch cleanup

Only reached after a successful merge/rebase, one confirmation per step.

```text
 Gait  ~/…/Python/DockerTgBot  ⎇ deploy4 (main)  paseo ✓                                  [?] help
────────────────────────────────────────────────────────────────────────────────────────────────────
 Branch cleanup   feature/polls  (fully merged into deploy4 ✓)                                      
                                                                                                    
 ▸ 1/4  Archive paseo workspace "polls"                                                             
        Its 2 agents get stopped, chat history stays and the workspace can be restored in paseo.    
        [y] archive    [n] skip    [q] stop cleanup                                                 
                                                                                                    
   2/4  Remove git worktree ../DTB-polls                                                            
        Deletes the directory. Clean, no untracked files, nothing is lost.                          
   3/4  Delete branch feature/polls                                                                 
        Local branch only, all commits are in deploy4, bak/feature/polls/… tag stays.               
   4/4  Remove .git/.gait/ state of this operation                                                  
        Excerpts, symlinks in .git/.gait/tmp/, commit-msg.txt, state.json.                          
────────────────────────────────────────────────────────────────────────────────────────────────────
 y yes   n skip   q stop
```

- Done steps get ✓ green / `skipped` dim, the active step is bold.
- Steps that don't apply (no paseo, no worktree) are listed dim with the reason, not asked.
- A dirty worktree turns step 2 red: `! 2 untracked files would be deleted: …`.

### S26 Result summary

```text
 ┌ Done ───────────────────────────────────────────────────────────┐
 │                                                                 │
 │  ✓ feature/polls rebased onto deploy4 (4 commits)               │
 │  ✓ deploy4 fast-forwarded 9f8e7d → 6f6f6f                       │
 │    ai/prompt.md auto-merged in 2 commits                        │
 │    1 conflict resolved manually (abc123de)                      │
 │    backup: bak/feature/polls/…                                  │
 │                                                                 │
 │  ⏎ continue to cleanup (S25)     p push deploy4     esc menu    │
 └─────────────────────────────────────────────────────────────────┘
```

- Failure/abort variant: red frame, `✗ rebase aborted, feature/polls restored from bak/…`, no cleanup option.

### S27 Help overlay

```text
 ┌ Keys ───────────────────────────────────────────────────────────┐
 │  global       ?  help     esc  back     q  quit                 │
 │  diff viewer  F7 / ⇧F7   next / previous hunk                   │
 │               1  take main side     2  take feature side        │
 │               3  both, main first   4  both, feature first      │
 │               e  edit hunk    E  edit full file    W  whole file│
 │  conflict     n  continue operation    C  continue mode         │
 │               M  commit message        A  abort                 │
 │  lists        space  select    /  filter                        │
 └─────────────────────────────────────────────────────────────────┘
```

- Labels `main side` / `feature side` are replaced with the actual branch names when opened during an operation.

### S28 Abort confirmation

```text
 ┌ Abort rebase? ──────────────────────────────────────────────────┐
 │  feature/polls is reset to bak/feature/polls/… (feed42).        │
 │  deploy4 is untouched. Manual resolutions so far are lost.      │
 │                                                                 │
 │  [y] abort      [n] keep going                                  │
 └─────────────────────────────────────────────────────────────────┘
```

- Red frame.

## Open points for the next round

- The spec's `## v1` section ends at "It should", so v1 scope isn't covered beyond "TUI app".
- The backup tag name format is shown as `bak/feature/polls/…` until `scripts/tag_backup.py` is checked during implementation.
- `#` escaping is assumed to be `\#`.

## Verification

- Every view named in `ai/initial.md` has a mock: main menu (S01), worktrees + paseo (S02), rebase/merge (S03–S05), base/base (S04), commits/rename/cherry-pick (S20–S22), fetch/pull (S23–S24), conflict landing, commit detail, repo browser/viewer, diff browser/viewer, editor, commit message (S06–S16), continue mode (S17–S19), cleanup (S25).
- After saving to `ai/plans/tui-mocks.md`, view it in a monospace renderer to spot misaligned box borders.
