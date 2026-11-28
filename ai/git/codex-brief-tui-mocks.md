# Brief: Gait TUI mocks HTML viewer

Repository: /Users/user/Documents/programming/Python/Gait, branch `mane`.
Follow `CLAUDE.md` and the code-style guides in `ai/skills/code-style/references/` (md.md for any markdown).

## Your part

Create exactly one new file, `ai/mocks/tui-mocks.html`, self-contained (no build step, no CDN, opens from disk via file://).
It shows every screen mock of `ai/plans/002_gait-tui-screen-mocks.md` (S00 … S30, including the a/b variants), plus the variants the plan mentions only in notes where cheap: S01 with the adopted-git banner, S03 merge variant, S05 paused, S06 merge / adopted / impossible-`n` banner, S08 commit mode, S19 no-TTY, S26 failure, S29 with Abort selected.
The plan is the spec: copy the mock texts from it, and turn the styling notes under each mock into colors.

## Design decisions already made

- Store each screen in a `<script type="text/x-ansi" data-id="S06" data-title="Conflict overview" data-keys="..." ...>` block (so `<<<<<<<` etc. need no HTML escaping), and render each into its own `<pre>`.
- Colors are written as ANSI SGR escapes in printf notation `\e[...m` inside those blocks (the parser should also accept a real ESC char).
- Small built-in SGR parser: reset 0, bold 1, dim 2, italic 3, underline 4, inverse 7, resets 22/23/24/27/39/49, fg 30–37/90–97, bg 40–47/100–107, `38;5;n` and `48;5;n` (256-color palette).
- Dark terminal look (bg ~#1e1e1e, fg ~#d0d0d0), monospace font stack like Menlo, "SF Mono", Consolas, monospace.
- Color mapping from the plan's conventions:
  - main/destination blue (34), branch magenta (35), shas yellow (33).
  - ✓ green (32), ✗ red (31), ✎/⟳ yellow, dim (2) for applied/irrelevant.
  - title bar inverse (7) with `Gait` bold, padded to the full width.
  - yellow resume banner (30;43), red reason banner (97;41).
  - selected row with `•` and background `48;5;24` across the whole line.
  - added lines background `48;5;22`, removed lines `48;5;52`.
  - code style (shell commands, paths in instructions) 37 on `48;5;16`.
  - deep blue `38;5;33` for the S18 fast-forward line.
- Toolbar toggles:
  - "all screens" (default: every screen below each other with its S-number, title and a one-line description) vs "interactive".
  - `--color=always` / `--color=never` (never strips the escapes).
  - "interactive TTY" / "no TTY" (shows the no-TTY variants instead, e.g. S19 no-TTY output, and S18 without colors).
- Interactive mode:
  - One screen at a time; `data-keys` maps keys from the screen's footer to target screens, e.g. `enter:S08 o:S07 e:S13 C:S17 A:S29 esc:back`.
  - Key names: enter, S-enter, esc, tab, space, up, down, left, right, F7, S-F7, PageUp, PageDown, and single letters/digits (case-sensitive).
  - `esc:back` = `history.back()`.
  - Navigation writes the id as URL hash (`#S06`), hashchange renders it, reload keeps the screen.
  - Below the screen, show its mapped keys as clickable chips; mark keys that only simulate an event (e.g. "simulate conflict" from S05 to S06) as "(sim)".
  - A small screen index for jumping is welcome.
- Overlays (S04, S09a, S11, S19, S22, S22a, S26, S27, S29, S30):
  - Mark with `data-overlay` and a default `data-parent`.
  - Interactive mode draws them over the previously shown non-overlay screen ("all screens" mode: over the default parent), parent dimmed, box near the top and centered.
  - The overlay's own footer lines (put them after a separator line in the block) replace the parent's footer, i.e. everything after the parent's last `────` rule line (plan S29: while a dialog is open the page footer shows only the dialog's keys).
- Mock widths around 100 columns as in the plan; keep box borders aligned.

## Rules

- No commit, stash, reset, rebase or push; leave the new file in the working tree. This overrides any "Commit style" line.
- Don't edit the plan, `ai/initial.md`, or any other existing file; unrelated untracked files stay as they are.
- No repo-wide fixing scripts. Don't read `.env` files.
- No Gait implementation, only this viewer.

## Verification

- Open the file in a headless browser if one is available; otherwise at least check the JS parses (e.g. with node) and that every `data-keys` target id exists.
- Check "all screens" renders every screen.
- Walk S01 → S03 → S05a → S05 → S06 → S08 → S09 → S09a via keys.
- Flip the color and TTY toggles.

## Report back

The changed files, each verification step with its result, screens or variants you skipped, and any deviations from the plan.
