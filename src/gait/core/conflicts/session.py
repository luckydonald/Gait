"""Resolve and undo conflicts in a saved operation's working tree."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from gait.core.conflicts.files import file_target, read_image, read_index, restore_index, stage_image, text_content, write_image
from gait.core.conflicts.models import Choice, FileImage, FileRevision, HunkResolution, IndexEntry, ResolutionRecord
from gait.core.conflicts.parse import Applied, Document, Plain, annotate_applied, parse_conflicts
from gait.core.conflicts.resolve import render_resolution, resolve_hunk
from gait.core.git.repo import Repository
from gait.core.operation import OperationError
from gait.core.roles import GitStage, Roles
from gait.core.state import OperationState, StateStore


@dataclass(frozen=True, slots=True)
class ConflictFile:
    path: Path
    record: ResolutionRecord
    document: Document
    unmerged: bool
    externally_edited: bool

    @property
    def unresolved_hunks(self) -> int:
        if self.externally_edited:
            return len(self.document.hunks)
        return sum(hunk.number not in self.record.current.choices for hunk in self.document.hunks)

    @property
    def applied_lines(self) -> int:
        return sum(len(part.lines) for part in self.document.segments if isinstance(part, Applied))


class ConflictSession:
    def __init__(self, repo: Repository, state: OperationState) -> None:
        self.repo = repo
        self.state = state
        self.store = StateStore(repo)

    @property
    def roles(self) -> Roles:
        role = "destination" if self.state.kind in {"cherry-pick", "patch"} else "main"
        return Roles(self.state.destination, self.state.branch, role)

    @property
    def step(self) -> str:
        if self.state.kind == "merge":
            return self.state.source_head
        if self.state.index < len(self.state.commits):
            return self.state.commits[self.state.index]
        return self.state.source_head or self.state.step_head

    def key(self, path: Path) -> str:
        return f"{self.step}:{path.as_posix()}"

    def refresh_state(self) -> None:
        current = self.store.load_operation()
        if current is None or current.operation_id != self.state.operation_id or current.phase != "conflict":
            raise OperationError("The operation moved to another step. Reopen the resolver.")
        if current.index != self.state.index or current.step_head != self.state.step_head:
            raise OperationError("The operation moved to another step. Reopen the resolver.")
        self.state.resolutions = current.resolutions
        self.state.edits = current.edits

    async def known_paths(self) -> tuple[Path, ...]:
        status = await self.repo.status()
        prefix = f"{self.step}:"
        recorded = (Path(value.path) for key, value in self.state.resolutions.items() if key.startswith(prefix))
        return tuple(dict.fromkeys((*status.unmerged, *recorded)))

    async def file(self, path: Path) -> ConflictFile:
        target = file_target(self.repo, path)
        image = read_image(target)
        index = await read_index(self.repo, path)
        original = FileRevision(image=image, index=index)
        record = self.state.resolutions.get(self.key(path), ResolutionRecord(path=path.as_posix(), initial=original, current=original))
        edited = image != record.current.image or index != record.current.index
        if record.current.whole and not edited:
            current = text_content(image)
            document = Document((Plain(tuple(current.splitlines(keepends=True))),)) if current else Document(())
        else:
            content = text_content(image if edited else (record.current.basis or record.initial.image))
            document = parse_conflicts(content) if content is not None else Document(())
            main = next((entry for entry in record.initial.index if entry.stage == GitStage.MAIN), None)
            if main is not None and content is not None:
                main_text = text_content(await stage_image(self.repo, main))
                if main_text is not None:
                    document = annotate_applied(document, main_text)
        return ConflictFile(path, record, document, any(entry.stage > 0 for entry in index), edited)

    async def files(self) -> list[ConflictFile]:
        return list(await asyncio.gather(*(self.file(path) for path in await self.known_paths())))

    async def take_hunk(self, path: Path, number: int, choice: Choice, edited: tuple[str, ...] = ()) -> ConflictFile:
        with self.store.operation_lock():
            self.refresh_state()
            current = await self.file(path)
            if current.externally_edited:
                raise OperationError(f"{path} changed outside the resolver. Review or stage the edited file first.")
            hunk = next((part for part in current.document.hunks if part.number == number), None)
            if hunk is None:
                raise OperationError("This hunk no longer exists.")
            record = current.record.model_copy(deep=True)
            choices = record.current.choices | {number: resolve_hunk(hunk, choice, edited)}
            content = render_resolution(current.document, choices)
            image = FileImage(kind="file", data=content.encode("utf-8"), permissions=record.current.image.permissions)
            document = parse_conflicts(content)
            should_stage = not (document.hunks or document.malformed)
            if not should_stage and not current.unmerged:
                raise OperationError("This resolution would reintroduce markers into an already staged file.")
            await self.apply(path, record, image, choices=choices, basis=record.current.basis, stage=should_stage)
        return await self.file(path)

    async def take_file(self, path: Path, choice: Choice, *, overwrite: bool = False) -> ConflictFile:
        if choice not in {"main", "branch"}:
            raise OperationError("Choose a Git side for the whole file.")
        with self.store.operation_lock():
            self.refresh_state()
            current = await self.file(path)
            if current.externally_edited and not overwrite:
                raise OperationError(f"{path} has manual edits. Confirm the whole-file replacement first.")
            record = current.record.model_copy(deep=True)
            stage = GitStage.MAIN if choice == "main" else GitStage.BRANCH
            entry = next((entry for entry in record.initial.index if entry.stage == stage), None)
            image = await stage_image(self.repo, entry)
            if current.externally_edited:
                record.current = FileRevision(
                    image=read_image(file_target(self.repo, path)), index=await read_index(self.repo, path),
                )
            await self.apply(path, record, image, whole=choice, stage=True)
        return await self.file(path)

    async def apply(
        self, path: Path, record: ResolutionRecord, image: FileImage, *,
        choices: dict[int, HunkResolution] | None = None, whole: Choice | None = None,
        basis: FileImage | None = None, stage: bool,
    ) -> None:
        before = record.current
        target = file_target(self.repo, path)
        key = self.key(path)
        saved_record = self.state.resolutions.get(key)
        try:
            write_image(target, image)
            if stage:
                await self.repo.git.run("--literal-pathspecs", "add", "-A", "--", path.as_posix())
            record.undo.append(before)
            record.current = FileRevision(
                image=read_image(target), index=await read_index(self.repo, path), choices=choices or {}, whole=whole, basis=basis,
            )
            self.state.resolutions[key] = record
            self.store.save_operation(self.state)
        except BaseException:
            write_image(target, before.image)
            await restore_index(self.repo, path, before.index)
            if saved_record is not None:
                self.state.resolutions[key] = saved_record
            else:
                self.state.resolutions.pop(key, None)
            raise

    async def record_edit(self, file: ConflictFile, before: FileImage, after: FileImage) -> None:
        with self.store.operation_lock():
            self.refresh_state()
            target = file_target(self.repo, file.path)
            index = await read_index(self.repo, file.path)
            if read_image(target) != after or index != file.record.current.index:
                raise OperationError("The edited file or its index changed. Review it before applying.")
            if after == before:
                return
            doc = parse_conflicts(text_content(after) or "")
            clean = not (doc.hunks or doc.malformed)
            record = file.record.model_copy(deep=True)
            if file.externally_edited or record.current.image != before:
                record.current = FileRevision(image=before, index=index, basis=before)
            await self.apply(
                file.path, record, after, whole="edited" if clean else None, basis=after,
                stage=clean and (after.kind == "missing" or text_content(after) is not None),
            )

    async def undo(self, path: Path) -> ConflictFile:
        with self.store.operation_lock():
            self.refresh_state()
            file = await self.file(path)
            if file.externally_edited:
                raise OperationError(f"{path} changed outside the resolver.")
            if not file.record.undo:
                raise OperationError("There is no resolution to undo for this file.")
            record = file.record.model_copy(deep=True)
            before = record.current
            previous = record.undo.pop()
            target = file_target(self.repo, path)
            try:
                write_image(target, previous.image)
                await restore_index(self.repo, path, previous.index)
                record.current = previous
                self.state.resolutions[self.key(path)] = record
                self.store.save_operation(self.state)
            except BaseException:
                write_image(target, before.image)
                await restore_index(self.repo, path, before.index)
                self.state.resolutions[self.key(path)] = file.record
                raise
        return await self.file(path)


def text_merge_candidate(index: list[IndexEntry]) -> bool:
    sides = {entry.stage for entry in index if entry.mode in {"100644", "100755"}}
    return {GitStage.MAIN, GitStage.BRANCH} <= sides


async def stage_external_resolutions(repo: Repository) -> tuple[Path, ...]:
    for path in (await repo.status()).unmerged:
        index = await read_index(repo, path)
        if not text_merge_candidate(index):
            continue
        target = file_target(repo, path)
        content = text_content(read_image(target))
        if content is None:
            continue
        document = parse_conflicts(content)
        if not document.hunks and not document.malformed:
            await repo.git.run("--literal-pathspecs", "add", "--", path.as_posix())
    return (await repo.status()).unmerged
