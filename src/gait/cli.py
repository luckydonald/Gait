"""Command-line entry point for Gait."""

import asyncio
import sys
from argparse import ArgumentParser
from importlib.metadata import version
from pathlib import Path


async def abort(path: Path) -> int:
    from gait.core.abort import abort_operation
    from gait.core.git.repo import Repository

    try:
        report = await abort_operation(await Repository.open(path))
    except (OSError, RuntimeError, ValueError) as error:
        print(f"gait: {error}", file=sys.stderr)
        return 1
    print(f"gait: {report.message}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(prog="gait", description="Git operations and conflict resolution in your terminal")
    parser.add_argument("--version", action="version", version=f"gait {version('gait')}")
    parser.add_argument("action", nargs="?", help="a checkout path or abort")
    parser.add_argument("path", nargs="?", type=Path, help="checkout path for abort")
    arguments = parser.parse_args(argv)
    if arguments.action == "abort":
        return asyncio.run(abort(arguments.path or Path.cwd()))
    if arguments.path is not None:
        parser.error("provide at most one checkout path")

    from gait.ui.app import GaitApp

    app = GaitApp(Path(arguments.action) if arguments.action else Path.cwd())
    app.run()
    if app.exit_message:
        print(app.exit_message)
    return app.return_code or 0
