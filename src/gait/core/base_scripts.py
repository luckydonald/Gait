"""Import the scripts of a checkout built on luckydonald/base."""

import contextlib
import importlib
import importlib.util
import sys
from collections.abc import Callable, Generator
from pathlib import Path
from types import ModuleType
from uuid import uuid4

from gait.core.git.repo import Repository
from gait.core.operation import OperationError

BASE_REF = "refs/remotes/base/base"


async def uses_base(repo: Repository) -> bool:
    result = await repo.git.run("show-ref", "--verify", "--quiet", BASE_REF, check=False)
    return not result.returncode


@contextlib.contextmanager
def load_script(path: Path, submodule: str | None = None) -> Generator[ModuleType]:
    """Import a script file, or the `submodule` of a package directory, and forget it again.

    Every repository, and every replayed commit, can carry a different version.
    """
    name = f"gait_base_script_{uuid4().hex}"
    write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # A `__pycache__` would dirty checkouts which don't ignore it.
    try:
        importlib.invalidate_caches()
        spec = importlib.util.spec_from_file_location(
            name, path / "__init__.py" if submodule else path,
            submodule_search_locations=[str(path)] if submodule else None,
        )
        if spec is None or spec.loader is None:
            raise OperationError(f"{path} can't be imported.")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        yield importlib.import_module(f"{name}.{submodule}") if submodule else module
    finally:
        for loaded in [module for module in sys.modules if module == name or module.startswith(f"{name}.")]:
            del sys.modules[loaded]
        sys.dont_write_bytecode = write_bytecode


def api_function(module: ModuleType, version: int, name: str) -> Callable[..., object]:
    """The function `name` of a script's public API, if the script offers the expected version."""
    found: object = getattr(module, "API_VERSION", None)
    if found != version:
        raise OperationError(f"Gait needs version {version} of the script's API, this checkout has {found!r}.")
    function: object = getattr(module, name, None)
    if not callable(function):
        raise OperationError(f"The script's API has no {name} function.")
    return function
