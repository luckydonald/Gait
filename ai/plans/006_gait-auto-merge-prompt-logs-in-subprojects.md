# Gait: auto-merge prompt logs in subprojects

## Context

A Gait rebase of `amiable-turkey` onto `deploy4` in DockerTgBot paused at commit 1/5 with `sync_todo/ai/prompt.md` unresolved (1 hunk).
That file is a plain append-on-both-sides prompt log, exactly what the prompt auto-merge exists for, so the pause should not have happened.

### Exact state of the failing run

Repository `~/Documents/programming/Python/DockerTgBot`, operation `e9eb51f409db4ce9b3aab6de2c7f3a72`, phase `conflict`, index 0, paused at 2026-11-29T12:27:20+01:00.

| Ref | Sha |
| --- | --- |
| `amiable-turkey` (branch, untouched) | `e590788c043d90b4c7d347c49931392f85a27ef5` |
| `deploy4` (destination, untouched) | `3872c43044b0416c3910c7211e7ed017a27ceb6b` |
| merge base | `86b01c3528dac7332aaddad5bafe3d5c335f443f` |
| backup tag `bak/e590788c043d90b4c7d347c49931392f85a27ef5` | `e590788c043d90b4c7d347c49931392f85a27ef5` |
| replay checkout `~/.paseo/worktrees/2ab13jsa/amiable-turkey` HEAD (detached) | `3872c43044b0416c3910c7211e7ed017a27ceb6b` |

Commits being replayed (oldest first):

1. `c849053c44e53016b8bc1d48839cdb27ef335b5e` Plan: Fix three plugin layout bugs. ← stopped here
2. `20a4e2913b672237527d6366a030729d8092212a` Plan update: Specify the fix for expanded todo alignment.
3. `2552bf9b28d1112c0670d358133b77a22caaa9ba` Run: Gave both todo popovers a definite height.
4. `3a58cc0df83fded3c3abef9c5a02fd3209008345` Run: Inset the tag mapping settings.
5. `e590788c043d90b4c7d347c49931392f85a27ef5` Run: Left-aligned the expanded todo body.

The only destination commit touching the file is `3872c4304` (sentry-sdk pin).
Index stages of `sync_todo/ai/prompt.md`: base `73d096b4` (5067 lines), main `93ade092` (+4 lines appended), branch `2f3e2a4e` (+5 lines appended).

### Root cause

`auto_resolve_prompts` in `src/gait/core/replay_apply.py:23` only accepts the exact repo-relative paths `ai/prompt.md` and `ai/query.md`.
DockerTgBot is a monorepo whose base lives per subproject, so the log is at `sync_todo/ai/prompt.md` and was skipped.
Running `merge_prompts` on the three real stages gives 0 conflicts and 5 appended lines, so the merge algorithm itself is fine; only the path filter is wrong.
The same exact-match set is duplicated in `src/gait/ui/screens/preview.py:59` (conflict hints), so subproject logs also show up as false conflict hints there.

Two related gaps found on the way:

- Resuming an already paused conflict (phase `conflict` in `Sequencer.run_step`, `src/gait/core/sequencer.py:163`) only checks for unmerged paths and never retries the auto-merge, so this exact paused run would stay stuck even after the path fix.
- The cross-repo patch path (`git am -3` in `src/gait/core/transfer.py:~163`) never calls `auto_resolve_prompts` at all.

## Changes

1. **One prompt-log predicate.** Add `is_prompt_log(path: Path) -> bool` to `src/gait/core/prompt_merge.py`: true when `path.parts[-2:]` is `("ai", "prompt.md")` or `("ai", "query.md")`, at any depth.
   Use it in `replay_apply.auto_resolve_prompts` and in `ui/screens/preview.py` instead of the two literal sets.
2. **Retry on resume.** In `Sequencer.run_step`, phase `conflict`: before checking `status.unmerged`, run `auto_resolve_prompts` on unmerged prompt logs whose working file is still identical to the pause (its `continuation.files_digest` entry equals `state.pause_files`).
   Skip the retry when `pause_files` has no entry for the file.
   Record notes in `state.prompt_notes` like the first attempt.
   Never overwrite a file the user already edited.
3. **Cross-repo patches.** In `transfer.py`, when `git am -3` stops with unmerged paths, call `auto_resolve_prompts` on the worktree; if nothing stays unmerged, continue with `git am --continue` in the same loop instead of entering phase `conflict`.
4. **UI text.** Wherever the result screen says `ai/prompt.md auto-merged` (`ui/screens/result.py:82`), list the actual paths from `prompt_notes` when they are not the root log.
5. **Tests** (`tests/test_prompt_merge.py`, `tests/test_sequencer.py`):
   - `is_prompt_log` for `ai/prompt.md`, `sync_todo/ai/prompt.md`, `a/b/ai/query.md`, and negatives (`ai/prompt.md.bak`, `xai/prompt.md`, `ai/sub/prompt.md`).
   - Extend `tests/fixtures/demo_repo.py` with a subproject log (`sub/ai/prompt.md`) appended on both sides; assert the rebase auto-merges it and records it in `prompt_notes`.
   - Resume test: simulate the old behavior (write the conflict, save state with phase `conflict` and `pause_files`), then `advance()` resolves the log and continues; a second variant with an edited file stays in `conflict`.
   - Cross-repo patch test with a prompt-log append on both sides.

## Recovering the DockerTgBot run

After the fix is installed (editable install, nothing to reinstall), run `gait continue` in DockerTgBot.
The `sync_todo/ai/prompt.md` digest still matches `pause_files` (`4f1690c7…`), so change 2 auto-merges it and the replay continues with commit 2/5.
If anything goes wrong, `gait abort` restores both refs above, which are unchanged.

## Verification

- `uv run pytest` and `uv run pyright` green.
- `gait status` in DockerTgBot before and after `gait continue`; confirm `sync_todo/ai/prompt.md` ends with the main lines (`❯ The initial command…`, `❯ Then investigate…`) followed by the branch lines (`❯ For the sync todo paseo plugin…`).
- After completion, `deploy4` and `amiable-turkey` point to the same new tip, whose first parent chain contains `3872c4304`.
