"""Command-line entry point for Gait."""

from argparse import ArgumentParser
from importlib.metadata import version
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(prog="gait", description="Git operations and conflict resolution in your terminal")
    parser.add_argument("--version", action="version", version=f"gait {version('gait')}")
    parser.add_argument("path", nargs="?", type=Path, default=Path.cwd(), help="path to the Git checkout")
    arguments = parser.parse_args(argv)

    from gait.ui.app import GaitApp

    GaitApp(arguments.path).run()
    return 0
