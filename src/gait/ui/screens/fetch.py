"""S23 fetch results, raw output and fetched commit drill-down."""

from dataclasses import replace
from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Static

from gait.core.fetch import FetchReport, FetchedBranch, fetch_all
from gait.ui.screens.base import BACK, ListScreen
from gait.ui.screens.history import CommitList
from gait.ui.theme import BRANCH, DANGER, MAIN, PASEO, SHA
from gait.ui.widgets.chrome import KeyFooter, TitleBar
from gait.ui.widgets.select_list import Row, SelectList


def change_label(branch: FetchedBranch, *, full: bool = False) -> Text:
    count = len(branch.commits)
    commits = f"{count} {'commit' if count == 1 else 'commits'}"
    if not branch.after:
        return Text("tracking branch removed")
    if not branch.before:
        return Text("new branch" + (f"   {commits}" if full else ""))
    label = Text(f"{count} new {'commit' if count == 1 else 'commits'}   " if full else "")
    return label.append(branch.before[:7], style=SHA).append(" → ").append(branch.after[:7], style=SHA)


def fetch_label(report: FetchReport) -> Text:
    failed = report.command.returncode != 0
    line = Text().append("✗ " if failed else "✓ ", style=DANGER if failed else PASEO)
    line.append(f"{report.remote:<11} ", style=MAIN)
    if failed:
        detail = report.command.error_text.strip().splitlines() or report.command.text.strip().splitlines()
        line.append(detail[0] if detail else f"git fetch exited {report.command.returncode}", style=DANGER)
    elif not report.branches:
        line.append("up to date", style="dim")
    else:
        for index, branch in enumerate(report.branches):
            if index:
                line.append(", ")
            if branch.before and len(branch.commits):
                n = len(branch.commits)
                line.append(f"{n} new {'commit' if n == 1 else 'commits'} on ").append(branch.name, style=MAIN)
            elif branch.before is None:
                line.append("new branch ").append(branch.name, style=BRANCH)
            else:
                line.append(branch.ref.removeprefix("refs/remotes/") + " ")
                line.append_text(change_label(branch))
    return line


class FetchScreen(ListScreen):
    screen_id = "S23"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "inspect", "show changes / error", key_display="⏎"),
        Binding("r", "raw", "raw output"),
        Binding("p", "pull", "pull now"),
        BACK,
    ]

    def __init__(self) -> None:
        super().__init__()
        self.reports: dict[str, FetchReport] = {}
        self.fetching = True

    def contents(self) -> ComposeResult:
        yield Static(" git fetch --all\n", classes="pane-heading")
        yield Static(" Fetching remotes…", id="fetch-status")
        yield SelectList(self.saved, id="fetch-results")

    def on_mount(self) -> None:
        chrome = self.query_one(TitleBar)
        chrome.title_context = replace(chrome.title_context, operation="FETCH", branch="", role="", counts=Text())
        chrome.refresh()
        self.run_worker(self.fetch(), group="fetch", exclusive=True)

    async def fetch(self) -> None:
        repo = self.gait.view.repo
        status = self.query_one("#fetch-status", Static)
        try:
            reports = await fetch_all(repo)
            self.reports = {report.remote: report for report in reports}
            self.listing.set_rows([Row(report.remote, fetch_label(report)) for report in reports])
            status.display = not reports
            if not reports:
                status.update(" No remotes configured for fetch --all.")
            await self.gait.refresh_repo(repo)
        except (OSError, RuntimeError, ValueError) as error:
            status.display = False
            self.reason(str(error))
        finally:
            self.fetching = False

    @property
    def chosen(self) -> FetchReport | None:
        return self.reports.get(self.saved.selection or "")

    def action_inspect(self) -> None:
        report = self.chosen
        if report is None:
            return
        if report.command.returncode:
            self.gait.push_screen(FetchOutput(report))
        elif report.branches:
            self.gait.push_screen(FetchChanges(report))
        else:
            self.reason(f"{report.remote} has no new tracking changes.")

    def action_raw(self) -> None:
        if report := self.chosen:
            self.gait.push_screen(FetchOutput(report))

    def action_pull(self) -> None:
        if self.fetching:
            self.reason("Wait for the fetch to finish.")
        else:
            self.gait.show_pull(self, tuple(self.reports.values()))


class FetchChanges(ListScreen):
    screen_id = "S23a"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "commits", "commits", key_display="⏎"),
        BACK,
    ]

    def __init__(self, report: FetchReport) -> None:
        super().__init__()
        self.report = report

    def contents(self) -> ComposeResult:
        yield Static(f" {self.report.remote}: fetched changes\n", classes="pane-heading", markup=False)
        yield SelectList(self.saved, id="fetch-changes")

    def on_mount(self) -> None:
        chrome = self.query_one(TitleBar)
        chrome.title_context = replace(chrome.title_context, operation="FETCH", branch="", role="", counts=Text())
        chrome.refresh()
        self.listing.set_rows([
            Row(branch.ref, Text(f"{branch.name:<20}", style=MAIN if branch.before else BRANCH).append_text(change_label(branch, full=True)))
            for branch in self.report.branches
        ])

    def action_commits(self) -> None:
        selected = next((branch for branch in self.report.branches if branch.ref == self.saved.selection), None)
        if selected is None or not selected.commits:
            self.reason("This ref change brought in no commits.")
        else:
            self.gait.push_history(CommitList(selected.ref, list(selected.commits)))


class FetchOutput(ModalScreen[None]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "close", "close", key_display="esc"),
    ]

    def __init__(self, report: FetchReport) -> None:
        super().__init__(classes="gait-modal")
        self.report = report

    def compose(self) -> ComposeResult:
        result = self.report.command
        frame = VerticalScroll(classes="picker-frame")
        detail = "failed" if result.returncode else "output"
        frame.border_title = f"git fetch {self.report.remote} · {detail}"
        content = "\n".join(text.strip("\n") for text in (result.text, result.error_text) if text)
        with frame:
            yield Static(content or "(no output)", markup=False)
        yield KeyFooter()

    def action_close(self) -> None:
        self.dismiss()
