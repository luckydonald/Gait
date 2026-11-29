"""A temporary, mirrored excerpt with a bounded editable range."""

from os import getpid
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from shutil import rmtree
from tempfile import mkdtemp

from gait.core.conflicts.files import read_image, text_content, write_image
from gait.core.conflicts.models import FileImage
from gait.core.conflicts.parse import parse_conflicts
from gait.core.operation import OperationError
from gait.core.state import atomic_write

END = "%%%%%%% end of excerpt, this line is not written back"


def parse_excerpt(text: str) -> str:
    header, newline, remainder = text.partition("\n")
    if not newline or not header.startswith("%%%%%%% excerpt of "):
        raise OperationError("Keep the Gait excerpt header.")
    body, separator, ending = remainder.rpartition(END)
    if not separator or ending.strip():
        raise OperationError("Keep the Gait excerpt footer.")
    return body


@dataclass(slots=True)
class Scratch:
    directory: Path
    path: Path
    links: list[Path] = field(default_factory=list[Path])

    @classmethod
    def create(cls, filename: str, link_dirs: tuple[Path, ...] = (), *, operation_id: str = "") -> Scratch:
        directory = Path(mkdtemp(prefix="gait-")).resolve()
        scratch = cls(directory, directory / filename)
        try:
            (directory / ".gait-editor").write_text(operation_id, encoding="utf-8")
            for parent in dict.fromkeys(link_dirs):
                parent.mkdir(parents=True, exist_ok=True)
                link = parent / directory.name
                link.symlink_to(directory, target_is_directory=True)
                scratch.links.append(link)
        except BaseException:
            scratch.close()
            raise
        return scratch

    def close(self) -> None:
        for link in self.links:
            if link.is_symlink() and link.resolve() == self.directory:
                link.unlink()
        if self.directory.is_dir():
            rmtree(self.directory)


@dataclass(slots=True)
class Excerpt:
    source: Path
    display: Path
    scratch: Scratch
    original: FileImage
    latest: FileImage
    start: int
    end: int
    previous: str = ""
    saves: int = 0
    external_after_save: bool = False

    @classmethod
    def open(
        cls, source: Path, display: Path, span: tuple[int, int], link_dirs: tuple[Path, ...], *, operation_id: str = "",
    ) -> Excerpt:
        image = read_image(source)
        text = text_content(image)
        if text is None:
            raise OperationError("The excerpt requires a UTF-8 text file.")
        start, end = max(0, span[0] - 10), min(len(text.splitlines()), span[1] + 10)
        filename = f"{display.as_posix().replace('/', '__')}__L{start + 1}-{end}{display.suffix}"
        scratch = Scratch.create(filename, link_dirs, operation_id=operation_id)
        excerpt = cls(source, display, scratch, image, image, start, end)
        try:
            excerpt.refresh_document()
        except BaseException:
            scratch.close()
            raise
        return excerpt

    def refresh_document(self) -> None:
        text = self.latest.data.decode("utf-8")
        body = "".join(text.splitlines(keepends=True)[self.start:self.end])
        header = f"%%%%%%% excerpt of {self.display}:{self.start + 1}-{self.end} via Gait (PID {getpid()}), this line is not written back"
        self.previous = f"{header}\n{body}{'' if not body or body.endswith(chr(10)) else chr(10)}{END}\n"
        atomic_write(self.scratch.path, self.previous)

    @property
    def markers(self) -> int:
        return len(parse_conflicts(parse_excerpt(self.previous)).hunks)

    def sync(self) -> bool:
        edited = self.scratch.path.read_bytes().decode("utf-8")
        current = read_image(self.source)
        if edited == self.previous and current == self.latest:
            return False
        if current != self.latest:
            if edited != self.previous:
                raise OperationError("Both files changed. Reconcile the worktree and excerpt before applying.")
            current_text = text_content(current)
            if current_text is None:
                raise OperationError("The worktree file is no longer UTF-8 text.")
            old_lines = self.latest.data.decode("utf-8").splitlines(keepends=True)
            new_lines = current_text.splitlines(keepends=True)
            start, end = self.start, self.end
            for tag, left, right, new_left, new_right in SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes():
                if tag == "equal":
                    continue
                if right <= self.start:
                    start += (new_right - new_left) - (right - left)
                if left < self.end:
                    end += (new_right - new_left) - (right - left)
            if self.saves:
                self.external_after_save = True
            else:
                self.original = current
            self.latest = current
            self.start, self.end = min(len(new_lines), max(0, start)), min(len(new_lines), max(start, end))
            self.refresh_document()
            return True
        body = parse_excerpt(edited)
        lines = self.latest.data.decode("utf-8").splitlines(keepends=True)
        if self.end == len(lines) and lines and not lines[-1].endswith("\n"):
            body = body.removesuffix("\n")
        merged = "".join(lines[:self.start]) + body + "".join(lines[self.end:])
        image = self.latest.model_copy(update={"data": merged.encode("utf-8")})
        write_image(self.source, image)
        self.latest = image
        self.end = self.start + len(body.splitlines())
        self.previous = edited
        self.saves += 1
        return True

    def discard(self) -> None:
        if self.saves and (self.external_after_save or read_image(self.source) != self.latest):
            raise OperationError("The worktree changed again. Review the edits before discarding.")
        if self.saves:
            write_image(self.source, self.original)
        self.scratch.close()
