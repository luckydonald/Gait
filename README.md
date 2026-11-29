# Gait

Gait is a terminal interface for Git operations and conflict resolution.

## Install

Install Gait from this checkout with [uv](https://docs.astral.sh/uv/).
Gait requires Python 3.14 or later.

```sh
uv tool install . --editable
```

Run `gait /path/to/checkout` from any directory, or run `gait` in the checkout you want to open.
Use `gait --version` to check the installation.

## Resume a rebase

If the destination branch gains commits during a rebase and fast-forward, Gait pauses before updating the branches.
Choose **Replay** in the terminal UI or run `gait continue --restack` to replay your resolved commits onto the new tip.
Use `gait abort` to restore the original feature branch.

## Develop

```sh
uv run pytest
uv run pyright
uv run gait .
```
