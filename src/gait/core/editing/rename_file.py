"""Round-trip the selected commit messages in the batch editor."""

import re

from gait.core.operation import OperationError

MARKER = re.compile(r"^== ([0-9a-f]{7,64}) ==$")


def encode_body(message: str) -> str:
    return "\n".join("\\" + line if MARKER.fullmatch(line.lstrip("\\")) else line for line in message.split("\n"))


def decode_body(message: str) -> str:
    return "\n".join(
        line[1:] if line.startswith("\\") and MARKER.fullmatch(line.lstrip("\\")) else line
        for line in message.split("\n")
    )


def render_rename(branch: str, messages: dict[str, str]) -> str:
    blocks = [f"%% Rename {len(messages)} commits on '{branch}'. Edit messages, keep the `== sha ==` lines. %%"]
    blocks.extend(f"== {sha} ==\n{encode_body(message)}" for sha, message in messages.items())
    return "\n\n".join(blocks) + "\n"


def parse_rename(content: str, expected: set[str]) -> dict[str, str]:
    content = content.replace("\r\n", "\n").removesuffix("\n")
    matches = list(re.finditer(r"^== ([0-9a-f]{7,64}) ==$", content, re.MULTILINE))
    result: dict[str, str] = {}
    for index, match in enumerate(matches):
        sha = match[1]
        if sha in result or sha not in expected:
            raise OperationError(f"Unexpected or repeated commit marker: {sha}.")
        start = match.end() + 1
        end = matches[index + 1].start() if index + 1 < len(matches) else len(content)
        body = content[start:end]
        if index + 1 < len(matches):
            body = body.removesuffix("\n\n")
        result[sha] = decode_body(body)
    if result.keys() != expected:
        raise OperationError("Keep one SHA marker for each selected commit.")
    return result
