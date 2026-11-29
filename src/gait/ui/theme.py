"""Colors from the Gait terminal mocks."""

from rich.text import Text

from gait.core.git.repo import AheadBehind

PASEO = "#00aa00"

MAIN = "#5599ff"
BRANCH = "#dd77dd"
OPERATION = "#d7af00"
SHA = "#d7af00"
DANGER = "#ff5f5f"
SPINNER = "⟳"


def ahead_behind_text(counts: AheadBehind) -> Text:
    return Text.assemble(
        (f"↑{counts.ahead}", PASEO if counts.ahead else "dim"),
        " ",
        (f"↓{counts.behind}", DANGER if counts.behind else "dim"),
    )
