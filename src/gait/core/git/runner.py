"""Async subprocess access with lossless Git output."""

import asyncio
import os
import shlex
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CommandResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: bytes
    stderr: bytes

    @property
    def text(self) -> str:
        return self.stdout.decode("utf-8", errors="surrogateescape")

    @property
    def error_text(self) -> str:
        return self.stderr.decode("utf-8", errors="replace")


class CommandError(RuntimeError):
    def __init__(self, result: CommandResult) -> None:
        self.result = result
        detail = result.error_text.strip() or result.text.strip()
        super().__init__(f"{shlex.join(result.argv)} exited {result.returncode}" + (f"\n{detail}" if detail else ""))


async def run_command(
    *argv: str,
    cwd: Path,
    input_data: bytes | None = None,
    env: dict[str, str] | None = None,
    check: bool = True,
) -> CommandResult:
    process = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        env=os.environ | (env or {}),
        stdin=asyncio.subprocess.PIPE if input_data is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await process.communicate(input_data)
    except asyncio.CancelledError:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        await process.communicate()
        raise
    assert process.returncode is not None
    result = CommandResult(argv, process.returncode, stdout, stderr)
    if check and result.returncode:
        raise CommandError(result)
    return result


@dataclass(frozen=True, slots=True)
class Git:
    cwd: Path

    async def run(
        self,
        *args: str,
        input_data: bytes | None = None,
        env: dict[str, str] | None = None,
        check: bool = True,
    ) -> CommandResult:
        return await run_command(
            "git", *args, cwd=self.cwd, input_data=input_data, env={"LC_ALL": "C"} | (env or {}), check=check
        )

    async def text(self, *args: str) -> str:
        return (await self.run(*args)).text
