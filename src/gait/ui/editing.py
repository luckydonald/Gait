"""Connect editor sessions to their Textual callers."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from time import monotonic

from textual.app import SuspendNotSupported

from gait.core.conflicts.files import file_target, read_image, write_image
from gait.core.conflicts.parse import Hunk
from gait.core.conflicts.session import ConflictSession
from gait.core.editing.commit_msg import message_defaults, parse_message, render_message
from gait.core.editing.editor import Editor, launch_detached, resolve_editor, run_terminal
from gait.core.editing.excerpt import Excerpt, Scratch
from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.replay_apply import MERGE_MESSAGE
from gait.core.state import CommitEdit, StateStore, atomic_write
from gait.core.transfer import transfer_source
from gait.ui.screens.base import GaitScreen
from gait.ui.screens.browser import FileBrowser
from gait.ui.screens.conflict import ConflictOverview
from gait.ui.screens.editor import EditJob, EditorWatch
from gait.ui.screens.hunks import HunkView
from gait.ui.screens.preview import OperationPreview


async def edit(screen: GaitScreen, repo: Repository, job: EditJob, editor: Editor | None = None) -> None:
    original: bytes | None = None
    try:
        editor = editor or await resolve_editor(repo)
        original = job.path.read_bytes()
        if editor.kind == "detached":
            await launch_detached(editor, job.path, repo.root)
            screen.gait.push_screen(EditorWatch(editor, job))
            return
        started = monotonic()
        with screen.gait.suspend():
            code = run_terminal(editor, job.path, repo.root)
        if code:
            if job.path.read_bytes() != original:
                screen.gait.push_screen(EditorWatch(editor, job))
                return
            job.discard()
            screen.reason(f"{editor.name} exited with status {code}.")
            return
        if editor.kind == "auto" and monotonic() - started < 1 and job.path.read_bytes() == original:
            screen.gait.push_screen(EditorWatch(editor, job))
            return
        if job.excerpt:
            job.excerpt.sync()
        await job.accept()
        screen.gait.notify(f"{editor.name} exited")
    except (OSError, RuntimeError, ValueError, SuspendNotSupported) as error:
        if original is not None and job.path.exists() and job.path.read_bytes() != original:
            if editor:
                screen.gait.push_screen(EditorWatch(editor, job))
                return
        if job.scratch:
            job.scratch.close()
        screen.reason(str(error))


async def message_job(
    screen: GaitScreen, repo: Repository, defaults: CommitEdit, context: tuple[str, ...],
    apply: Callable[[CommitEdit], Awaitable[None]], *, operation_id: str = "",
) -> None:
    scratch = Scratch.create("commit-msg.txt", (StateStore(repo).editor_directory,), operation_id=operation_id)
    try:
        original = render_message(defaults, context)
        atomic_write(scratch.path, original)
    except BaseException:
        scratch.close()
        raise

    async def accept() -> None:
        text = scratch.path.read_text(encoding="utf-8")
        if text != original:
            await apply(parse_message(text))
        scratch.close()

    await edit(screen, repo, EditJob(repo.root, scratch.path, "Editing commit message", accept, scratch.close, scratch, message=True))


async def preview_message(screen: OperationPreview, selection: str) -> None:
    repo, plan = screen.gait.view.repo, screen.plan
    try:
        if selection == MERGE_MESSAGE:
            defaults = await message_defaults(repo, None, f"Merge branch ‘{plan.source.name}’ into {plan.destination.name}", screen.edits.get(selection))
            context = (f"Merging branch '{plan.source.name}' into '{plan.destination.name}'",)
        else:
            index = next(index for index, commit in enumerate(plan.commits, 1) if commit.sha == selection)
            defaults = await message_defaults(repo, selection, existing=screen.edits.get(selection))
            context = (f"Rebasing commit №{index} {selection}", f"from branch '{plan.source.name}' onto '{plan.destination.name}'")

        async def apply(change: CommitEdit) -> None:
            screen.edits[selection] = change
            screen.refresh_rows()

        await message_job(screen, repo, defaults, context, apply)
    except (OSError, RuntimeError, ValueError) as error:
        screen.reason(str(error))


async def conflict_message(screen: ConflictOverview) -> None:
    session = screen.session
    state = session.state
    key = MERGE_MESSAGE if state.kind == "merge" else session.step
    try:
        if state.kind == "merge":
            defaults = await message_defaults(session.repo, None, f"Merge branch ‘{state.branch}’ into {state.destination}", state.edits.get(key))
            context = (f"Merging branch '{state.branch}' into '{state.destination}'",)
        else:
            defaults = await message_defaults(await transfer_source(session.repo, state), session.step, existing=state.edits.get(key))
            context = (f"{state.kind.capitalize()} commit №{state.index + 1} {session.step}", f"from branch '{state.branch}' onto '{state.destination}'")

        async def apply(change: CommitEdit) -> None:
            with session.store.operation_lock():
                session.refresh_state()
                state.edits[key] = change
                session.store.save_operation(state)
            screen.refresh_message()

        await message_job(screen, session.repo, defaults, context, apply, operation_id=state.operation_id)
    except (OSError, RuntimeError, ValueError) as error:
        screen.reason(str(error))


async def edit_hunk(screen: HunkView) -> None:
    file, session = screen.file, screen.session
    if file.externally_edited:
        screen.reason("Open the working file to review its manual edits first.")
        return
    target = screen.selected
    if target is None:
        return
    start = 0
    for item in file.document.segments:
        if isinstance(item, Hunk):
            choice = file.record.current.choices.get(item.number)
            count = len(choice.lines if choice else item.raw)
            if item.number == target.number:
                break
        else:
            count = len(item.lines)
        start += count
    else:
        return
    try:
        excerpt = Excerpt.open(
            file_target(session.repo, file.path), file.path, (start, start + count),
            (session.store.editor_directory, StateStore(screen.gait.view.repo).editor_directory),
            operation_id=session.state.operation_id,
        )

        async def accept() -> None:
            await session.record_edit(file, excerpt.original, excerpt.latest)
            excerpt.scratch.close()
            await screen.reload_file()

        heading = f"Editing  {file.path}  lines {excerpt.start + 1}–{excerpt.end}  (hunk {target.number} ± 10 lines)"
        await edit(screen, session.repo, EditJob(
            session.repo.root, excerpt.scratch.path, heading, accept, excerpt.discard, excerpt.scratch, excerpt,
        ))
    except (OSError, RuntimeError, ValueError) as error:
        screen.reason(str(error))


async def edit_file(screen: GaitScreen, repo: Repository, path: Path, session: ConflictSession | None) -> None:
    try:
        target = file_target(repo, path)
        original = read_image(target)
        if original.kind != "file":
            raise OperationError("Choose a regular working-tree file to edit.")
        conflict = None
        if session and repo.root == session.repo.root and path in await session.known_paths():
            conflict = await session.file(path)

        async def accept() -> None:
            if session and conflict:
                await session.record_edit(conflict, original, read_image(target))
            if isinstance(screen, HunkView):
                await screen.reload_file()
            elif isinstance(screen, FileBrowser):
                await screen.refresh_files()

        def discard() -> None:
            write_image(target, original)

        await edit(screen, repo, EditJob(repo.root, target, f"Editing  {path}", accept, discard))
    except (OSError, RuntimeError, ValueError) as error:
        screen.reason(str(error))
