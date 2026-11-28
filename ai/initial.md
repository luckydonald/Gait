This is a newly bootstrapped repo, using `base/base` to get started quickly. Here's what we'll gonna build,
please follow /commit-with-lplp-style and /code-style along the way.
Also, if not done already, please enable /plan mode for this.

To run it in the agent you may use `@ai/initial.md`.

# Initial plan

## Gait

Gait = Git for AI

Git viewer for AI times

## Plan

I need a tool to merge and rebase repos for me.

Currently i'm doing it with PyCharm, but launching that _only_ for merging and git operations is a bit stupid.
Therefore I wanna have the needed changes as a standalone tool.

Though this is in the python folder, long term this could be an App Store app, + windows + linux releases.

For now we'll prototype it in python though, for fast iteration.

## Main objective:

Use current dir unless `giat <path>` is specified.


1. List git worktrees
2. Allow to merge/rebase git worktrees
3. Show recent commits
4. Rename commits (batched)
5. `paseo` integration
  - detect `paseo` existence, otherwise disable
  - integreate with paseo's workspaces, instead of (just) git worktrees
6. Allow to merge-in/rebase-onto `base/base`
7. After merges/rebases asks to clean up (only if the merge was successful!)
8. Cherry pick commit(s)
9. **conflict resolve mode**
10. direct conflict editor or exit+fix+continue mode
11. `git fetch --all`
12. `git pull` (using the **conflict resolve mode**, too)


### Rebase+FF or Merge branches
#### Rebase a branch:
0. Tag the branch with `bak/…`, utilizing the existing tag backup script for that.
   - If that script needs a argument for the branch name to use, adapt it in `../base` as an attributed commit there (`[base] [Gait] …: …`).
   - possibly importing it and calling it's funcs is cleaner.
   - If needed, adapt that script in @../base/ as an attributed commit there (`[base] [Gait] …: …`).
1. Rebase on whatever is considered onto _"main"_; often `deploy4` (`../DockerTgBot`) or `mane` (pretty much every other project on my github, including `base/base` seeded ones)
2. Fast-forward-only-merge that in; In other words move the _"main"_ branch tip to that rebased branch, without dropping commits.
   - unless there are merge conflicts, fully automatic
   - Merge conflicts in `ai/prompt.md` (formally `ai/query.md`)
     - are usually just appended lines (new prompts added) and/or small whitespace corrections in older prompts.
     - however with two worktrees starting at a specific _"main"_ commit, them both adding stuff will conflict.
     - those shall be resolved by applying the current branch's addition to the previous file. In other words:
       1. use the _"main"_ version of `ai/prompt.md`
       2. apply non-conflicting changes.
          For example those could be:
          - whitespaces or small fixes in previous versions
          - and possibly the addition of the new prompt if there were no other propmpts in the meantime causing conflicts
       3. add the lines the old diff added at the end
       4. If that was clean, we're good and done with that commit. Otherwise we need to go into **conflict resolve mode**, described below.
     - Note that a commit can contain files other than `ai/prompt.md`, which needs to be resolved too.
       - it would use the standard rebase diff applying system.
       - if those files cause an rebase merge conflict, also enters the **conflict resolve mode**.
       - just the `ai/prompt.md` would be merged as described above.
       - so it would already resolve the `ai/prompt.md` conflicts automatically as described above (as good as possible), and you'd get only the unmergable stuff.
       - so it's just like a normal rebase conflict with extra handling for the `ai/prompt.md`.
     - non-conflicting lines should also be applied already, no need to having to say "yes" to all of them _only_ because there was a conflict in some other line. Files without conflicts also merge without needing confirmation.
       - if you need the full context of that change (the other changes in that file with the conflict), see the **conflict resolve mode**'s commit detail view.
3. Run **Branch Cleanup** for the just merged branch
#### Merge:
- pretty straight forward like rebase just as a single merge
- incoperates the `prompt.md` merge logic as described for the rebase above
- Also goes into **conflict resolve mode** after everything we can is merged/applied already.
- Run **Branch Cleanup** for the just merged branch

### Branch Cleanup

After it's done for the just merged branch it will (as available; ask for confirmation of each, being verbose about the effects):

1. archive Paseo workspaces
2. close (remove) git worktrees
3. remove git branch
4. remove `./.git/.gait/` files no longer needed (see **Direct Editor** and **`continue` Mode**)


### conflict resolve mode
Conflicts will happen. We need a way to easily merge/resolve them.

#### Usually needed for decisions:
- which branch into/onto which branch
- current rebase commit it's breaking on
  - to understand what exactly that commit changed back when it was made
  - needs to show
    - sha1 (6+)
    - message
    - commit's _"original"_ diff
      - including other files it touched which may already be applied in the current working directory
  - the merge branch variant is similar to that, albeit not per commit obviously
- diff to apply (the remaining, conflicting changes)
  - depending on mode (exit+fix+continue or direct editor) you would edit it now or later
  - see **direct conflict editor or exit+fix+continue mode**

### direct conflict editor or exit+fix+continue mode

To resolve conflicts there shall be two general pathes.
1. Get an editor launched directly to edit & resolve the diff.
2. Exits, so you can fix it in the way you like, and then call the tool with `continue`.

#### Direct Editor

You edit the issues without interrupting the script.
Basically first you got the issue detais displayed as described above in **conflict resolve mode**.
Then you get a list of files, and select the one you want to edit.

Now you get the diffs displayed.
You have the option to use _"main" branch name_ or _branch name to merge_ in full (in other programs often named use theirs/use mine)
The _use theirs/mine_ naming is often confusing wording, so it should be clearly worded which is the main branch we want to merge into and which is the one we actually want to merge, i.e. the feature branch.
The rebase and the actual-merge function the same in that regard, just the former ones has (possibly) conflicts multiple times (per commit) while merge would have only one (the branch merge).
Also a custom choice to edit the full file diff in the editor.
The custom choice remains as edit option once the file is changed in some way, so you can at all time just open the file in the text editor, and do custom changes as needed.

Additionally to the full file choices, there's also the per diff block (that had some git lingo I forgot. Hunch? Hulk? Bulk? Bunch?).
So you'd be able to apply those by choosing the side to take for each of them, or both (where you choose the order), and custom.
After you merged it that way you can still quickly jump into custom (now: edit).
The custom editor opens the file with like 10 lines before and after the diff, and the diff marked as the usual diff conflict marker thingo.
This custom file excerpt can be a temp file if needed, best path would be in a temporary folder in the OS's temp dir.
Additionally it'd get symlinked in `.git/.gait/tmp/<temp dir or file>` (both in _"root repo", and the `git worktree` dir) for better navigation.
This will be cleaned up after it's applied (that conflict merge one, not the full rebase/merge operation).
Whatever is edited to that excerpt is brought back to the current merge conflict (I guess the local file in the working directory); This does not yet has to be resolved yet.
We watch that file for changes, and keep applying them; it's basically a proxy / both-way-mirroring to those selected lines.
The jumping to the next diff uses JetBrain-typical hotkeys: <kbd>F7</kbd> to move to the next conflict, <kbd>shift</kbd> + <kbd>F7</kbd> to move to the previous.

You can also edit the current commit message.
So the previously used commit message for that commit (rebase) or the merge message (full merge).
It would do the same open-in-editor kinda stuff as diffs does, minus the selection part.
It would also contain the commit metadata to directly and easily edit, which would be author and commiter name, email and date.
The file would look like the following:
```commit-msg.txt
Rebasing commit №12 abc123deadbeef000010aee123 from branch 'feature/whatever' onto 'origin/mane' %%
%% Edit message and/or metadata below %%

This is a commit message I entered for that commit lololol
It even has some body and then a lot of empty lines


but then another line
# some line with a `#` at the beginning which was part of the original commit, and should still be afterwards.


| Git Attribute | Value | Origin |
| ------------- | ----- | ------ |
| Author Name   | `Lucky Lucy` | original commit |
| Author Mail   | `m1-mac-2024._.code@luckydonald.de` | original commit |
| Author Date   | `2026-11-28 20:40:59 CET` | original commit |
| Commit Name   | `Lucky Lucy` | `git config user.name` |
| Commit Mail   | `m1-mac-2024._.code@luckydonald.de` | `git config user.email` |
| Commit Date   | `2026-11-28 20:40:59 CET` | `date +????` |
```

Notes:
- The `#` at beginning lines shall be escaped, i.e. `#`
- the table's value should be filled with the _Origin_ stuff, remove the _Origin_ column.
- if it already has Commit values already are set different to Author on that commit, keep those.
- `№1` is the 12th commit of that rebase procedure.

This file is tracked for edits similar to the diffs itself. Until you confirm to merge, we keep checking for changes.

Notice that there are two types of file editor executables we support:
1. those where you can wait for termination to know the file was edited (or unchanged)
   - e.g. `nano` and usually `$EDITOR`.
   - those are easy to handle, as we just wait for process termination.
2. editors spawning a new window or tab in an already running process and then exiting early (independent of saving or closing the file).
   - for those the file change listener exists.
   - e.g. `pycharm <path>` (depends on system and/or if already running)

Add a option to change from that editor mode to continue mode.

#### `continue` mode
- This is similar to `git rebase --continue` etc.
- Useful for AI to use this tool, as it can then inspect the directory itself with normal file read MCPs, and fix it with file write MCP functions. Then it would run the app again with the continue flag, until the next unresolvable conflict or it's successful.
- But obviously also as interactive user mode, who just wants to use the IDE without setting up `$EDITOR` etc.
- Uses the same files and pathes as the interactive editor described above, just without the need to launch an application and/or file watchers. At the next call it's assumed to be edited. (Not assumed to be fully resolved, this needs to be rechecked)
- Calling the continue mode or interactive editor mode will first check for resumable state.

### Main Menu

#### Conflict resolution main menu

Notice that we are basically in a menu for the conflict, with those different pages.
- overview/landing page (leads to file/repo browser)
- repo file browser (starts in repo root, or last dir if used previously) (leads to file viewer)
- repo file viewer
- file editor (usually external)
- diff file browser (file browser, but just the changed files) (leads to file viewer)
- diff file viewer (shows the file with diffs highlighted)
  - normal lines (no bg)
  - diffs we wanna apply with highlighting (background green or red)
  - allows to quickly jump to next/prev diffs
  - has the full file or diff edit options as previously described


## v1

- TUI app
- It should 



