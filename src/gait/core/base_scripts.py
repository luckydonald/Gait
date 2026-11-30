"""Import the scripts of a checkout built on luckydonald/base."""

import contextlib
import importlib
import importlib.util
import sys
from collections.abc import Generator
from pathlib import Path
from types import ModuleType
from uuid import uuid4

from gait.core.operation import OperationError


@contextlib.contextmanager
def load_library(directory: Path) -> Generator[ModuleType]:
    """Import the sync package of one checkout and forget it again.

    Every repository, and every replayed commit, can carry a different version.
    """
    name = f"gait_settings_lib_{uuid4().hex}"
    write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # A `__pycache__` would dirty checkouts which don't ignore it.
    try:
        importlib.invalidate_caches()
        spec = importlib.util.spec_from_file_location(
            name, directory / "__init__.py", submodule_search_locations=[str(directory)],
        )
        if spec is None or spec.loader is None:
            raise OperationError(f"{directory} is not a Python package.")
        package = importlib.util.module_from_spec(spec)
        sys.modules[name] = package
        spec.loader.exec_module(package)
        yield importlib.import_module(f"{name}.api")
    finally:
        for loaded in [module for module in sys.modules if module == name or module.startswith(f"{name}.")]:
            del sys.modules[loaded]
        sys.dont_write_bytecode = write_bytecode
