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

## Develop

```sh
uv run pytest
uv run pyright
uv run gait .
```
