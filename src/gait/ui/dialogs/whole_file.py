"""S11 whole-file resolution choices."""

from rich.text import Text

from gait.core.conflicts.models import Choice
from gait.core.conflicts.session import ConflictFile
from gait.core.roles import Roles
from gait.ui.dialogs.picker import PickerDialog
from gait.ui.theme import BRANCH, MAIN


class WholeFilePicker(PickerDialog[Choice]):
    def __init__(self, roles: Roles, file: ConflictFile) -> None:
        choices: list[tuple[Choice, Text]] = [
            ("main", Text(f"Take {roles.main} ({roles.main_role})", style=MAIN)),
            ("branch", Text(f"Take {roles.branch} (branch)", style=BRANCH)),
            ("edited", Text("Edit whole file in editor")),
        ]
        edited = file.externally_edited or any(pick.choice == "edited" for pick in file.record.current.choices.values())
        super().__init__(f"Resolve whole file: {file.path}", choices, "edited" if edited else "main")
