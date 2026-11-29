# Gait: build the TUI application

## Context

`ai/initial.md` specifies Gait ("Git for AI"), a standalone TUI that replaces PyCharm for merging, rebasing, cherry-picking and conflict resolution, with paseo integration and an AI-friendly `continue` mode.
The screens are already agreed on:

- `ai/plans/002_gait-tui-screen-mocks.md` holds every screen (S00–S30) with behavior notes. It is the functional spec.
- `ai/mocks/tui-mocks.html` renders the same screens with colors and clickable key flows (83 mocks, incl. picker, boundary and resolved states not drawn in 002). It is the visual reference.
- `ai/plans/003_update.md` / `004_…` record the last review round (selectable `➤ Start …` rows, `Key) label` footer, file-boundary prompts, finish step).
- Where 002 and the HTML disagree, the HTML wins: it carries the newest review (e.g. no rule under the title bar or above the footer, gray footer bar with inverted `Key)` parts, `paseo ✓` green text on every screen, readable ahead/behind counters).

This plan turns those mocks into a working Python prototype.
It will be executed by Codex, so it is written as a self-contained brief.
Long term Gait may become a native app, so the git/operation core must not import any UI code.

## For the executing agent

- Enable `/commit-with-lplp-style` (`ai/skills/commit-with-lplp-style/SKILL.md`) before the first change and follow it throughout: one commit per finished phase (or smaller step), backup tag via `scripts/tag_backup.py`, fold `ai:` auto-commits, messages via `ai/git/pending-commit.md`, never commit unrelated files.
- Follow `CLAUDE.md` and `/code-style` (`ai/skills/code-style/references/py.md` for Python, `md.md` for every Markdown file incl. README/CHANGELOG).
  Highlights: Python 3.14+, full type annotations, native generics, async where practical, no `_private` names or modules (extract a module instead), tests for all core code, early returns.
- Work phase by phase in the order below; each phase ends with green tests (`uv run pytest`) and a type check (`uv run pyright` or `mypy --strict`, pick one in phase 0 and stay with it).
- Don't push, don't touch remotes, never run destructive git commands against real repos; tests use throwaway repos in `tmp_path`.
- Only the base change in phase 3 may touch `../base` (see there). Nothing else outside this repo.
- Unclear spec point: pick the option that matches the HTML mock, note it under **Decisions taken during implementation** at the end of this file (append), and continue.
- Report at the end: commits made, phases done, test results, deviations from the mocks, open questions.

## Stack

| Concern | Choice | Why |
| ------- | ------ | --- |
| Project | `uv`, root `pyproject.toml`, package `src/gait/`, console script `gait` | matches base tooling; `uv run gait <path>` during development |
| TUI | Textual | async, CSS styling, `ModalScreen` for overlays (S04, S09a, S11, S19, S22, S26, S27, S29, S30), per-screen bindings feed the footer, `App.suspend()` hands the terminal to `nano`/`vim`, kitty keyboard protocol for `shift+enter` |
| Plain output | Rich `Console` | S17/S18/S19 output, `--color=auto/always/never` |
| Syntax highlighting | Pygments via Rich `Syntax` | toggled with `h` |
| Models / state files | pydantic v2 | `.git/.gait/state.json`, `ui.json`, already used in base |
| File watching | `watchfiles` (async) | excerpt and commit-message mirroring for detached editors |
| Git access | `git` CLI via `asyncio.create_subprocess_exec` | exact porcelain behavior (worktrees, rerere, conflict styles), no libgit2 quirks |
| Tests | pytest, pytest-asyncio, Textual `run_test()` pilot, `pytest-textual-snapshot` | unit + flow + visual snapshots |

## Architecture

```text
src/gait/
  cli.py                 argparse entry: gait [path] | continue | resolve | abort | status | cleanup <branch>; --color
  core/                  no Textual imports
    git/runner.py        async git exec, errors with full stderr
    git/repo.py          worktrees (porcelain), branches, ahead/behind, log, status v2, remotes
    git/inprogress.py    detects plain git rebase/merge/cherry-pick/revert + unmerged paths
    roles.py             main/destination/branch roles; the ONLY place mapping git's ours/theirs
    state.py             OperationState (state.json) and UiState (ui.json) models + store
    backup.py            bak/<full sha1> tags
    sequencer.py         own replay engine for rebase / merge / cherry-pick / cross-repo patches
    prompt_merge.py      ai/prompt.md auto-resolution (pure function)
    conflicts/parse.py   diff3 marker parsing into plain / applied / hunk segments
    conflicts/resolve.py take main/branch/both orders, smart both-merge, whole file, undo stack
    editing/excerpt.py   ±10-line excerpts, temp dir, symlinks, two-way mirroring
    editing/commit_msg.py render/parse the %% … %% message + metadata table file
    editing/rename_file.py render/parse the batch rename file (== sha == blocks)
    editing/editor.py    editor resolution, terminal vs detached detection
    paseo.py             detection, workspaces, agents, archive
    shorten.py           branch / bak tag / worktree label shortening
    fetch.py, pull.py, cleanup.py, basebase.py
  ui/
    app.py               GaitApp, screen routing, ^C double-press guard, persistence of UiState
    theme.py, gait.tcss  colors from the mock conventions
    widgets/             TitleBar, KeyFooter, ReasonBanner, SelectList, HunkView, DiffView, FileTree, SplitPane
    screens/             one module per S-number family (dashboard.py = S01/S01a, setup.py = S03/S05a, …)
    dialogs/             confirm.py (S29), path_picker.py (S30), boundary prompts, hunk_resolve.py (S09a), …
  output/                plain renderers for S17, S18, S19-no-TTY
tests/
  fixtures/demo_repo.py  builds the mock scenario repo (also runnable: uv run python -m tests.fixtures.demo_repo /tmp/gait-demo)
```

### Key design points

- **Roles, never ours/theirs.** `roles.py` maps git stages to `main`/`destination` and `branch` once (during a rebase git's "ours" is the onto side). Every UI label goes through it.
- **Own sequencer instead of `git rebase`.** Needed for: per-commit `ai/prompt.md` handling, pre-edited messages and metadata (S05a/S13), "pause after this commit", per-commit progress (S05), continue mode and full abort.
  - Rebase: detach at the onto tip in the branch's worktree (a branch checked out elsewhere can't be checked out again; with no worktree, use a temp worktree under the git common dir `gait/wt/`), then per commit `git -c merge.conflictStyle=diff3 cherry-pick --no-commit <sha>`, run the prompt merge on `ai/prompt.md` (and the legacy `ai/query.md`), stop on remaining unmerged paths, else commit with the chosen message and `GIT_AUTHOR_*`/`GIT_COMMITTER_*`.
    At the end move the branch with `git update-ref <ref> <new> <expected-old>`, then fast-forward main (`git merge --ff-only` inside the checkout that has main, `update-ref` with old-value check if none).
  - Merge: `git merge --no-commit --no-ff` with diff3, prompt merge, then commit the edited merge message.
  - Cherry-pick: same per-commit loop onto the destination. Cross-repo (S22a): `git format-patch` + `git am -3` in the target checkout (local path, must be clean) or in a temp worktree of the remote branch, push only after confirmation.
  - State after every step goes to `state.json` (atomic write), so `gait continue` / restart resumes exactly.
  - Abort restores branch (and main, if already moved) from the backup tag / recorded old shas, removes operation state; adopted plain git ops use git's own `--abort`/`--continue`.
- **State locations.** Shared state in `$(git rev-parse --git-common-dir)/.gait/`, per-worktree links in `$(git rev-parse --git-dir)/.gait/tmp/` (in a worktree `.git` is a file, so never build `.git/.gait` paths by hand). `ui.json` survives operation cleanup.
- **Prompt merge** (`prompt_merge.py`, pure, heavily tested): input base/main/branch text, output merged text or a result with conflict hunks. Start from main; apply the branch's non-tail hunks that apply cleanly (whitespace and small fixes); append the lines the branch added at the end of the base file; any hunk that doesn't apply becomes a normal diff3 conflict hunk, so the file then shows up in S06 like any other.
- **Hunk model.** Parse the working file's markers into segments; "applied" lines (S09 `✓`) come from comparing the result with the main side. Choices and an undo stack per file live in `state.json` (saved hunk choices survive restarts). A file without markers is `git add`ed and shows `✓`.
- **Editors.** `$VISUAL` → `$EDITOR` → config `editor.command`; `editor.kind = terminal | detached | auto`. Terminal editors run inside `App.suspend()` in the foreground process group, so `^C` etc. reach them. Detached ones get the S12 watch page plus `watchfiles` mirroring; `^C` there needs a second press within 1 s.
- **Footer.** `KeyFooter` renders the active screen's bindings as `Key) label` (key part inverted, rest light on gray), wraps to several lines, labels follow the selection (`⏎) change branch` / `⏎) rebase`). A modal's bindings replace the parent's footer. The reason banner sits above it and clears on the next key.
- **Lists and scrolling.** `•` + background for the selection, `↑↓` 3 lines / `PgUp/PgDn` page−1 in scroll views, `End` resumes following, state (selection, multi-select, scroll, filter, expanded rows, browser mode, directory) is restored per screen id from `UiState`.
- **Shortening** (`shorten.py`): branch names from the front down to `…/a…3`, role tags never, `bak/<sha>` down to `bak/12345…`, `⌂ worktree X` → `⌂ X`, title bar drops paseo before shortening others.
- **Keys needing terminal support.** `shift+enter` (S30 submit) relies on the kitty keyboard protocol; also accept `ctrl+enter`/`cmd+enter` when received. F7/shift+F7 for hunks.
- **paseo.** `shutil.which("paseo")`; workspaces via `paseo workspace ls --json` matched by directory, agents via `paseo ls --json`, archive via `paseo workspace archive <id>`. Check the real JSON field names first and record them in a test fixture. Missing paseo hides the columns (S02 note).
- **Backup tags.** See phase 3.

## Phases

Each phase lists the screens it delivers; compare each with its HTML mock (same id) before committing.

0. **Skeleton.** `pyproject.toml` (requires-python `>=3.14`, deps above, dev group), `src/gait/cli.py` with `gait --version`, Textual app that shows S00 chrome, pytest + type checker config. Gait gets installed with `uv tool install . --editable` from this repo (so `gait` works in any directory); make that work, run it once, and document it in the README, `docs/README.md` section and `CHANGELOG.md` entry. If `uv` can't install 3.14, run `uv self update` once and note it.
1. **Core read layer + test fixtures.** `runner`, `repo`, `inprogress`, `shorten`, `state`, `paseo` (read-only), plus the from-scratch repo and paseo fixtures described under **Verification**. `tests/fixtures/demo_repo.py` builds the mock scenario: main `deploy4`, worktree `../DTB-polls` on `feature/polls` with 4 commits, one real conflict in `bot/polls.py` + `tests/test_polls.py`, a concurrent `ai/prompt.md` append on both sides, a `base/base` remote-like branch with an earlier merge.
2. **Navigation shell.** S01 (both panes, resume/adopt banner), S01a chain, S02, S27, S29, KeyFooter, ReasonBanner, UiState persistence, `q` with confirm during operations.
3. **Backup tag.** In `../base`, extend `scripts/°base/tag_backup.py` with an optional commit-ish argument (default `HEAD`), a `cwd` parameter and an importable `create_backup_tag(ref, cwd, remove_old=False) -> str`, as its own commit there with message `[base] [Gait] tag_backup: Accepted a commit-ish and cwd for backups of other branches.` (keep its existing style and CLI flags, run its tests in `scripts/°base/tests` if any).
   Do not merge base into Gait yourself; Gait's `core/backup.py` loads the target repo's `scripts/tag_backup.py` via `importlib` when it exposes `create_backup_tag`, otherwise creates `bak/<full sha1>` with `git tag` itself (same name, no ancestor cleanup).
4. **Operations.** `sequencer` (rebase+ff, merge), `prompt_merge`, S03 (+ S03-merge, branch/main pickers), S05a (+ merge), S05 (follow/scroll, pause, paused state, `C`, abort), S26 (+ failure), `gait abort`.
5. **Conflict resolve mode.** S06 (+ merge, adopted, blocked, resolved), S07, S08 (all modes, collapsed single-entry dirs), S09, S09a, S10 (+ variants, boundary prompts, unresolved guard, finish), S11, S16, `n) continue`.
6. **Editors.** `excerpt`, `commit_msg`, `editor`, S12 (+ discard confirm, message variant), S12a format, S13 (+ merge), S14.
7. **Continue mode.** `gait continue | resolve | abort | status`, S17 exit message, S18 outputs and exit codes (0 done, 1 still conflicted, 2 usage/no TTY), S19 + S19-no-TTY, adoption of plain git operations from the S01 banner.
8. **Cleanup.** S25 per-step confirmation (worktree removal through S29 when dirty), paseo archive, branch delete, `.gait` operation state removal, `gait cleanup <branch>`.
9. **Commits.** S20, S20a (expandable merges), S21 (+ editor file, rewrite confirm; backup first, warns about pushed commits), S22 (+ destination picker, `CHERRY-PICK n/m` progress), S22a (+ branch picker), S30.
10. **Fetch & pull.** S23 (+ raw error), S23a → S01a chain, S24 (rebase / merge / ff-only with reason banner, conflicts through phase 5).
11. **base/base.** S04 detection (branched off vs merged-in vs both) and recommendation, then S03 with `base/base (branch)`. Rebase after an earlier merge stays greyed and goes through S29 with the warning; the rerere idea in 002's open points is out of scope until the user decides.

## Verification

- **Test repos from scratch.** No test relies on an existing repo or checked-in git data. Fixtures in `tests/fixtures/` run `git init` in `tmp_path` (isolated `HOME`/`GIT_CONFIG_GLOBAL`, fixed author and dates for stable output), create the commits, branches and `git worktree add` checkouts each scenario needs, and remove the worktrees afterwards (`git worktree remove --force`, then the tmp dir).
- **Paseo in tests.** Tests that need paseo are marked `@pytest.mark.paseo` and skipped when `shutil.which("paseo")` is `None` (or the daemon doesn't answer `paseo status`).
  Otherwise a fixture registers the generated repo with `paseo project create <path>` and the worktrees with `paseo workspace create --background --path <worktree> --title gait-test-<uuid>-…`, recording every returned id.
  Teardown always archives exactly those workspaces (`paseo workspace archive <id>`) and deletes the project (`paseo project delete <id>`), also when the test fails (finalizer, not end-of-test code).
  A session-level sweep removes leftovers whose title starts with `gait-test-` from earlier aborted runs; it never touches anything else.
- **Unit tests** for every `core/` module, especially `prompt_merge` (append-only, both sides append, whitespace fixes, real conflict), `conflicts` (parse, each resolution, smart both, undo), `shorten`, `commit_msg`/`rename_file` round trips, `sequencer` on fixture repos (clean rebase+ff, conflict stop → resolve → continue, pause, abort restores shas, merge, cherry-pick, cross-repo patch).
- **Flow tests** with Textual's pilot replaying the HTML walkthroughs: S01 → S03 → S05a → S05 → S06 → S08 → S09 → S09a → S10 → next-file prompt → finish → S06 resolved → `n` → S26 → S25; S29 wrapping/Escape/Cancel default; S30 tab completion and `⇧⏎`.
- **Snapshot tests** (`pytest-textual-snapshot`, 100×30) for each screen id that exists in the HTML; review the SVGs side by side with `ai/mocks/tui-mocks.html` and list visual deviations in the report.
- **CLI tests** for S17/S18/S19 text with `--color=never`, stable `gait:` prefixes and exit codes.
- **Manual smoke run** at the end: `uv run python -m tests.fixtures.demo_repo /tmp/gait-demo && uv run gait /tmp/gait-demo/DockerTgBot`, rebase `feature/polls` through a conflict with `nano` as `$EDITOR`, then `gait continue` in a second run.

## Decisions taken during implementation

- Phase 0 uses Pyright in strict mode for the phase gate. The startup chrome displays the supplied path, available Paseo indicator and quit binding. Repository context and the rest of the bindings arrive with phase 2.
- Phase 1 uses Paseo 0.18.1's `workspaceId`, `cwd` and `name` fields for workspace matching and `id`, `workspaceId` and `status` for agents. Fixture workspaces use local isolation so archiving leaves Git worktree teardown to the fixture.
- Phase 2 defaults the main role to the primary checkout’s branch. S01a uses actual commit authors and timestamps, and the initial S07 patch viewer shows Git’s diff headers. The S02 workspace-only rows belong to the current Paseo project.
- Phase 3 pins the commit to its full hash before invoking a checkout helper. The fallback leaves existing backups alone and fails if the requested tag points to another commit. The sibling base commit is `3bb60e1b528dd9a04e995574f4a3596c52adce17`.
- Phase 4 replays ordinary rebase commits in linear history order and uses a linked checkout under the common Git directory when a source branch has no checkout. Merge backups point at the destination tip so they preserve the ref the merge advances. S05 displays a saved conflict until the resolver lands in phase 5.
- Phase 5 keeps the chosen hunk selected after applying a resolution so the user sees the S10 review state before moving on. Undo restores the original Git index stages even after a file was staged. The original-patch view opens on the first unresolved file when available.
- Phase 6 uses `gait.editor.command` and `gait.editor.kind` in Git config and also accepts `editor.command` and `editor.kind`. Excerpt edits mirror both ways and report simultaneous edits without overwriting either version. The S13 snapshots show Gait’s file preview because terminal editors draw on the terminal while Textual is suspended.
- Phase 7 records the pending commit and a digest beside the `commit-msg.txt` checkpoint, so a draft can only apply to the step it was created for. The resume prompt compares worktree contents against the saved pause. Console states use the same renderer for CLI output and snapshots.
- Phase 8 checks that the source still belongs to the destination before destructive cleanup steps. A dirty checkout gets a second confirmation, including before archiving a Paseo-managed workspace that could remove it. Shell cleanup reads the same per-step choices from standard input.
- Phase 9 uses full commit IDs in the editor file and keeps trees and merge parents when rewriting messages. Patch transfers import the base blobs needed for Git’s three-way apply. A remote target retains the result on a local `gait/patch-*` branch and asks before pushing when selected. Path completion preserves the typed relative or home-relative spelling until submission.
- Phase 10 fetches each configured remote separately so its tracking-ref changes and full Git output can be inspected even when another remote fails. Pull previews the current checkout’s configured upstream. Pulls with no local divergence use a guarded fast-forward, and diverged rebase or merge uses the same checkpointed conflict resolver as branch operations.
- Phase 11 uses first-parent history to distinguish a direct fork from a merge of the shared base. A shared root alone alongside an explicit merge is classified as merged-in. S04 keeps its chosen direction and branches through setup so changing the operation cannot bypass the rebase warning.
