"""Read and write the commit message and its editable metadata."""

import re
from datetime import datetime, timedelta, timezone

from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.state import CommitEdit

FIELDS = (
    "Author Name", "Author Mail", "Author Date", "Commit Name", "Commit Mail", "Commit Date",
)
TABLE = "| Git Attribute | Value |"
INSTRUCTION = "%% Edit commit message and/or metadata below %%"


def metadata_values(edit: CommitEdit) -> tuple[str, ...]:
    return tuple(value or "" for value in (
        edit.author_name, edit.author_email, edit.author_date,
        edit.committer_name, edit.committer_email, edit.committer_date,
    ))


def render_message(edit: CommitEdit, context: tuple[str, ...]) -> str:
    headers = "\n".join(f"%% {line} %%" for line in context)
    rows = "\n".join(f"| {label} | `{value}` |" for label, value in zip(FIELDS, metadata_values(edit), strict=True))
    return f"{headers}\n\n{INSTRUCTION}\n\n{edit.message or ''}\n\n{TABLE}\n| ------------- | ----- |\n{rows}\n"


def parse_message(text: str) -> CommitEdit:
    text = text.replace("\r\n", "\n")
    start = text.find(f"\n{INSTRUCTION}\n\n")
    if start != -1:
        prefix = text[:start]
        if all(not line or (line.startswith("%% ") and line.endswith(" %%")) for line in prefix.splitlines()):
            text = text[start + len(INSTRUCTION) + 3:]
    message, separator, table = text.rpartition(f"\n\n{TABLE}\n")
    if not separator:
        raise OperationError("Keep the trailing Git Attribute table in the message file.")
    rows = table.splitlines()
    if len(rows) != len(FIELDS) + 1 or rows[0] != "| ------------- | ----- |":
        raise OperationError("Keep all six fields in the Git Attribute table.")
    values: list[str] = []
    for label, row in zip(FIELDS, rows[1:], strict=True):
        prefix = f"| {label} | `"
        if not row.startswith(prefix) or not row.endswith("` |"):
            raise OperationError(f"Keep the {label} row and its backticks.")
        value = row[len(prefix):-3]
        if not value or "\x00" in value:
            raise OperationError(f"Enter a value for {label}.")
        values.append(value)
    if "\x00" in message:
        raise OperationError("The commit message contains a NUL character.")
    return CommitEdit(
        message=message, author_name=values[0], author_email=values[1], author_date=values[2],
        committer_name=values[3], committer_email=values[4], committer_date=values[5],
    )


async def git_identity(repo: Repository) -> tuple[str, str, str]:
    line = (await repo.git.text("var", "GIT_COMMITTER_IDENT")).removesuffix("\n")
    match = re.fullmatch(r"(.*) <([^<>]*)> (\d+) ([+-])(\d\d)(\d\d)", line)
    if not match:
        raise OperationError("Git could not provide the configured committer identity.")
    name, email, timestamp, sign, hours, minutes = match.groups()
    offset = timedelta(hours=int(hours), minutes=int(minutes)) * (-1 if sign == "-" else 1)
    return name, email, datetime.fromtimestamp(int(timestamp), timezone(offset)).isoformat()


async def message_defaults(
    repo: Repository, sha: str | None, message: str = "", existing: CommitEdit | None = None,
) -> CommitEdit:
    committer = await git_identity(repo)
    author = committer
    if sha:
        sha = await repo.resolve(sha)
        output = await repo.git.text("show", "-s", "--format=%an%x00%ae%x00%aI%x00%cn%x00%ce%x00%cI%x00%B", sha, "--")
        name, email, date, commit_name, commit_email, commit_date, message = output.split("\0", 6)
        author = name, email, date
        if (commit_name, commit_email) != (name, email):
            committer = commit_name, commit_email, commit_date
        message = message.removesuffix("\n").removesuffix("\n")
    defaults = CommitEdit(
        message=message, author_name=author[0], author_email=author[1], author_date=author[2],
        committer_name=committer[0], committer_email=committer[1], committer_date=committer[2],
    )
    return defaults.model_copy(update=existing.model_dump(exclude_none=True)) if existing else defaults
