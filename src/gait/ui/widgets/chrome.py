"""Shared Gait title, keyboard footer and transient reason banner."""

from dataclasses import dataclass, field
from pathlib import Path

from rich.cells import cell_len
from rich.text import Text
from textual import events
from textual.screen import Screen
from textual.widgets import Static

from gait.core.shorten import cell_width, shorten_role, shorten_worktree, shortest_path, take_cells
from gait.ui.theme import BRANCH, MAIN, OPERATION, PASEO


@dataclass(frozen=True, slots=True)
class TitleContext:
    path: Path
    checkout: str = ""
    branch: str = ""
    role: str = ""
    counts: Text = field(default_factory=Text)
    paseo: str = ""
    operation: str = ""

    def render(self, width: int) -> Text:
        repo = shortest_path(self.path)
        path = Path(repo)
        checkout = self.checkout
        branch = f"⎇ {self.branch} ({self.role})" if self.branch and self.role else self.branch
        paseo = self.paseo
        counts = self.counts
        operation = self.operation

        def total_width() -> int:
            return 5 + sum(cell_width(str(value)) + 2 for value in (repo, checkout, branch, counts, paseo, operation) if value)

        if total_width() > width:
            paseo = ""
        if total_width() > width and checkout:
            checkout = shorten_worktree(checkout, max(8, cell_width(checkout) - total_width() + width))
        if total_width() > width:
            counts = Text()
        if total_width() > width:
            tail = "/".join(path.parts[-2:])
            repo = f"~/…/{tail}" if repo.startswith("~/") else f"…/{tail}"
        if total_width() > width and self.role:
            budget = max(cell_width(self.role) + 4, cell_width(branch) - total_width() + width - 2)
            branch = "⎇ " + shorten_role(self.branch, self.role, budget)
        if total_width() > width:
            repo = take_cells(repo, max(0, cell_width(repo) - total_width() + width - 1)) + "…"

        title = Text(" Gait", style="bold", no_wrap=True, overflow="ellipsis")
        for part in (
            Text(repo, style="not bold"),
            Text(checkout, style="bold"),
            Text(branch, style=f"not bold {MAIN if self.role in {'main', 'destination'} else BRANCH}"),
            Text(style="not bold").append_text(counts),
            Text(operation, style=f"bold black on {OPERATION}"),
            Text(paseo, style=f"not bold {PASEO}"),
        ):
            if part:
                title.append("  ").append_text(part)
        return title


class TitleBar(Static):
    def __init__(self, context: TitleContext) -> None:
        super().__init__(id="title-bar")
        self.title_context = context

    def render(self) -> Text:
        return self.title_context.render(self.size.width or 100)

    def on_resize(self, event: events.Resize) -> None:
        self.refresh()


class ReasonBanner(Static):
    def __init__(self) -> None:
        super().__init__(id="reason-banner", markup=False)
        self.display = False

    def show_reason(self, text: str) -> None:
        self.update(f" ! {text}")
        self.display = True

    def clear(self) -> None:
        self.display = False


class BindingLabels:
    def binding_label(self, action: str, default: str) -> str:
        return default

    def binding_display(self, action: str, default: str) -> str:
        return default

    def binding_tone(self, action: str) -> str:
        return ""


class KeyFooter(Static):
    def __init__(self) -> None:
        super().__init__(id="key-footer")

    def on_mount(self) -> None:
        self.screen.bindings_updated_signal.subscribe(self, self.update_bindings)  # pyright: ignore[reportUnknownMemberType]

    def update_bindings(self, screen: Screen[object]) -> None:
        self.refresh(layout=True)

    def on_resize(self, event: events.Resize) -> None:
        self.refresh(layout=True)

    def render(self) -> Text:
        labels: list[tuple[str, str, bool, str]] = []
        seen: set[tuple[str, str]] = set()
        for item in self.screen.active_bindings.values():
            binding = item.binding
            if not binding.show or not binding.description:
                continue
            display = binding.key_display or binding.key
            description = binding.description
            tone = ""
            if isinstance(item.node, BindingLabels):
                display = item.node.binding_display(binding.action, display)
                description = item.node.binding_label(binding.action, description)
                tone = item.node.binding_tone(binding.action)
            if not description:
                continue
            pair = display, description
            if pair not in seen:
                seen.add(pair)
                labels.append((display, description, item.enabled, tone))

        footer = Text(" ", no_wrap=True, overflow="crop")
        column = 1
        width = self.size.width or self.screen.size.width or 100
        for key, description, enabled, tone in labels:
            size = cell_len(key) + cell_len(description) + 2
            if column > 1 and column + 3 + size > width:
                footer.append("\n ")
                column = 1
            elif column > 1:
                footer.append("   ")
                column += 3
            footer.append(f"{key})", style="reverse" if enabled and tone != "dim" else "dim")
            footer.append(f" {description}", style=tone if enabled else "dim")
            column += size
        return footer
