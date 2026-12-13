"""Render planned notes with Jinja2 and write them into the Obsidian vault.

The only place in the export path that touches the filesystem and the templates (docs/ARCHITECTURE.md
§10). It knows ``structure/`` and Jinja2 — nothing about OCR, jobs, or HTTP.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path, PurePosixPath
from stat import S_IMODE, S_ISDIR, S_ISREG
from tempfile import NamedTemporaryFile
from threading import Lock

from jinja2 import Environment, FileSystemLoader

from marginalia.structure.mapper import NotePlan, NoteSource, Strategy, build_plan
from marginalia.structure.strategies import folder_index_path

_TEMPLATES_DIR = Path(__file__).parent / "templates"
_INDEX_BEGIN = "<!-- marginalia:folder-index -->"
_INDEX_END = "<!-- /marginalia:folder-index -->"
_INDEX_BLOCK = re.compile(
    rf"^(?:\A\ufeff)?{_INDEX_BEGIN}(?P<newline>\r?\n)"
    rf"(?P<links>(?:- \[\[[^\r\n]*\]\]\r?\n)*)^{_INDEX_END}(?=\r?$)",
    re.MULTILINE,
)
_TRANSCRIPT_MARKER = "<!-- marginalia:transcript sha256={} -->"
_TRANSCRIPT_HEADER = re.compile(r"\A---\r?\nsource: (?P<source>[^\r\n]+)\r?\npages: [0-9]+\r?\n---\r?\n\r?\n")
_TRANSCRIPT_DIGEST = re.compile(_TRANSCRIPT_MARKER.format(r"(?P<digest>[0-9a-f]{64})") + r"(?=\r?\n)")
_TRANSCRIPT_COMMENT = re.compile(r"^ {0,3}<!-- marginalia:transcript(?:[ \t]+[^<>]*)?-->[ \t]*$")
_FENCE_LINE = re.compile(r"^ {0,3}(?P<marker>`{3,}|~{3,})(?P<tail>.*)$")
_PRE_OPEN = re.compile(r"<pre(?=\s|>)", re.IGNORECASE)
_TAG_TAIL = re.compile(r"""(?:[^<>"']|"[^"]*"|'[^']*')*>""")
_PRE_CLOSE = re.compile(r"</pre\s*>", re.IGNORECASE)
_EXPORT_LOCK = Lock()
_PREVIEW_BYTE_LIMIT = 1024 * 1024
_DIFF_LINE_LIMIT = 2000


class ExportCollisionError(Exception):
    """A destination is already occupied by another file or export output."""


@dataclass(frozen=True)
class ExportConflictPreview:
    """The Markdown and filename the user must review before saving a copy."""

    path: str
    copy_path: str
    existing: str
    generated: str
    diff: str | None
    token: str
    vault_path: str


@dataclass(frozen=True)
class _CopyPlan:
    original: Path
    destination: Path
    existing: str
    generated: str
    token: str
    directory_id: tuple[int, int]


@dataclass(frozen=True)
class _Index:
    dest: Path
    markdown: str | None = None
    block: re.Match[str] | None = None


@dataclass(frozen=True)
class _Write:
    dest: Path
    markdown: str
    previous: str | None = None


def _environment() -> Environment:
    # autoescape=False on purpose: the output is Markdown, not HTML — escaping would corrupt it.
    return Environment(
        loader=FileSystemLoader(_TEMPLATES_DIR),
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def render_note(env: Environment, plan: NotePlan) -> str:
    """Render one planned note: a content note (Jinja2 template) or a wikilinks index."""
    if plan.source is not None:
        return _render_content(env, plan.source)
    return _render_index(plan.links or ())


def _render_content(env: Environment, source: NoteSource) -> str:
    template = env.get_template("note.md.j2")
    # Hash the complete UTF-8 output with only the digest field left empty.
    empty_marker = _TRANSCRIPT_MARKER.format("")
    markdown = template.render(source=_source_label(source), pages=source.pages_markdown, marker=empty_marker)
    digest = sha256(markdown.encode("utf-8")).hexdigest()
    return markdown.replace(f"\n{empty_marker}\n", f"\n{_TRANSCRIPT_MARKER.format(digest)}\n", 1)


def _source_label(source: NoteSource) -> str:
    return (PurePosixPath(source.source_rel_dir) / source.name).as_posix()


def _render_index(links: tuple[str, ...]) -> str:
    return f"{_INDEX_BEGIN}\n{_render_links(links)}{_INDEX_END}\n"


def _render_links(links: tuple[str, ...], newline: str = "\n") -> str:
    return "".join(f"- [[{name}]]{newline}" for name in links)


def _sort_links(links: set[str]) -> tuple[str, ...]:
    # Child index targets are vault-relative paths. Put them before notebook names.
    return tuple(sorted(links, key=lambda link: ("/" not in link.partition("|")[0], link)))


def _index_markdown(index: _Index, planned: tuple[str, ...]) -> str:
    if index.markdown is None or index.block is None:
        return _render_index(_sort_links(set(planned)))

    block = index.block
    existing = {line[4:-2] for line in block["links"].splitlines()}
    start, end = block.span("links")
    merged = _render_links(_sort_links(existing.union(planned)), block["newline"])
    return index.markdown[:start] + merged + index.markdown[end:]


def _resolve_directory(path: Path, label: str) -> Path:
    try:
        try:
            # Strict resolution reports a link loop even when pathlib's default would suppress it.
            return path.resolve(strict=True)
        except (FileNotFoundError, NotADirectoryError):
            return path.resolve()
    except (OSError, RuntimeError) as error:
        raise ExportCollisionError(f"Export destination {label} has an unresolvable directory.") from error


def _destination(root: Path, relative: PurePosixPath) -> Path:
    path = root / str(relative)
    parent = _resolve_directory(path.parent, relative.as_posix())
    if not parent.is_relative_to(root):
        raise ValueError(f"Note path escapes the vault: {relative}")
    # Keep the filename unresolved so a link is always an occupied destination.
    return parent / path.name


def _occupied(dest: Path) -> bool:
    try:
        dest.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        # A destination that cannot be inspected is unsafe to create or replace.
        return True
    return True


def _read_markdown(dest: Path) -> str | None:
    try:
        if S_ISREG(dest.lstat().st_mode):
            return dest.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return None


def _collision(root: Path, dest: Path, reason: str) -> ExportCollisionError:
    return ExportCollisionError(f"Export destination {dest.relative_to(root).as_posix()} {reason}.")


def _reserve(root: Path, dest: Path, reserved: set[Path]) -> None:
    if dest in reserved:
        raise _collision(root, dest, "is required by more than one output note")
    reserved.add(dest)


def _validate_parent_paths(root: Path, reserved: set[Path]) -> None:
    for dest in sorted(reserved):
        for parent in dest.parents:
            if parent in reserved or (_occupied(parent) and not parent.is_dir()):
                raise _collision(root, dest, "requires a parent folder occupied by a file")


def _is_unedited_transcript(markdown: str, source: NoteSource) -> bool:
    header = _TRANSCRIPT_HEADER.match(markdown)
    if header is None or header["source"] != _source_label(source):
        return False
    fingerprint = _TRANSCRIPT_DIGEST.match(markdown, header.end())
    if fingerprint is None:
        return False
    start, end = fingerprint.span("digest")
    unsigned = markdown[:start] + markdown[end:]
    return sha256(unsigned.encode("utf-8")).hexdigest() == fingerprint["digest"]


def _prepare_notebook(root: Path, dest: Path, source: NoteSource, env: Environment) -> _Write:
    previous = _read_markdown(dest)
    if _occupied(dest) and (previous is None or not _is_unedited_transcript(previous, source)):
        raise _collision(root, dest, "is occupied by a file that cannot be verified as an unedited transcript")
    return _Write(dest, _render_content(env, source), previous)


def _preformatted_end(markdown: str, start: int, end: int) -> int:
    pre_end = start
    for opener in _PRE_OPEN.finditer(markdown, start, end):
        if opener.start() < pre_end:
            continue
        tag = _TAG_TAIL.match(markdown, opener.end())
        if tag is None:
            continue
        closing = _PRE_CLOSE.search(markdown, tag.end())
        pre_end = closing.end() if closing else len(markdown)
        if pre_end >= end:
            break
    return pre_end


def _unquoted_export_markers(markdown: str) -> Iterator[tuple[str, int]]:
    opening = ""
    pre_end = 0
    offset = 0
    for raw_line in markdown.splitlines(keepends=True):
        start = offset
        offset += len(raw_line)
        line = raw_line.rstrip("\r\n")
        if start == 0:
            line = line.removeprefix("\ufeff")

        if start < pre_end:
            if pre_end < offset:
                pre_end = _preformatted_end(markdown, pre_end, offset)
            continue
        fence = _FENCE_LINE.match(line)
        if opening:
            if fence and fence["marker"].startswith(opening) and not fence["tail"].strip():
                opening = ""
        elif fence and (fence["marker"][0] == "~" or "`" not in fence["tail"]):
            opening = fence["marker"]
        elif line in (_INDEX_BEGIN, _INDEX_END) or _TRANSCRIPT_COMMENT.fullmatch(line):
            yield line, start
        else:
            pre_end = _preformatted_end(markdown, start, offset)


def _managed_index_block(markdown: str) -> re.Match[str] | None:
    if _TRANSCRIPT_HEADER.match(markdown.removeprefix("\ufeff")) is not None:
        return None
    markers = list(_unquoted_export_markers(markdown))
    if len(markers) != 2 or markers[0][0] != _INDEX_BEGIN or markers[1][0] != _INDEX_END:
        return None
    return _INDEX_BLOCK.match(markdown, markers[0][1])


def _select_index(root: Path, folder: PurePosixPath, reserved: set[Path]) -> _Index:
    preferred = _destination(root, folder_index_path(folder))
    fallback = _destination(root, folder_index_path(folder, suffixed=True))
    owned: list[_Index] = []
    available: list[Path] = []
    for dest in (preferred, fallback):
        if dest in reserved:
            continue
        if not _occupied(dest):
            available.append(dest)
            continue
        markdown = _read_markdown(dest)
        if markdown is None:
            continue
        block = _managed_index_block(markdown)
        if block is not None:
            owned.append(_Index(dest, markdown, block))

    if len(owned) > 1:
        raise _collision(root, preferred, f"has a second managed index at {fallback.name}")
    if owned:
        return owned[0]
    if available:
        return _Index(available[0])
    raise _collision(root, preferred, f"and its fallback {fallback.name} are occupied")


def _plan_writes(root: Path, plans: list[NotePlan]) -> list[_Write]:
    env = _environment()
    reserved: set[Path] = set()
    writes: list[_Write] = []
    index_plans: list[NotePlan] = []
    for plan in plans:
        if plan.source is None:
            index_plans.append(plan)
            continue
        dest = _destination(root, plan.dest_path)
        _reserve(root, dest, reserved)
        writes.append(_prepare_notebook(root, dest, plan.source, env))

    indexes: dict[PurePosixPath, _Index] = {}
    for plan in index_plans:
        folder = plan.dest_path.parent
        index = _select_index(root, folder, reserved)
        _reserve(root, index.dest, reserved)
        indexes[folder] = index

    _validate_parent_paths(root, reserved)
    for plan in index_plans:
        index = indexes[plan.dest_path.parent]
        child_links = []
        for child in plan.child_folders:
            target = indexes[child].dest.relative_to(root).with_suffix("").as_posix()
            child_links.append(f"{target}|{child.name}")
        planned = tuple(child_links) + (plan.links or ())
        writes.append(_Write(index.dest, _index_markdown(index, planned), index.markdown))
    return writes


def _write_note(root: Path, write: _Write) -> None:
    dest = write.dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    if write.previous is None:
        try:
            with dest.open("x", encoding="utf-8", newline="") as stream:
                stream.write(write.markdown)
        except FileExistsError:
            raise _collision(root, dest, "was occupied after export planning") from None
        return

    with NamedTemporaryFile(dir=dest.parent, delete=False) as temporary:
        pending = Path(temporary.name)
    try:
        pending.write_bytes(write.markdown.encode("utf-8"))
        if _read_markdown(dest) != write.previous:
            raise _collision(root, dest, "changed after export planning")
        pending.chmod(S_IMODE(dest.stat().st_mode))
        pending.replace(dest)
    finally:
        pending.unlink(missing_ok=True)


def export_notes(sources: list[NoteSource], strategies: list[Strategy], vault_root: Path) -> list[Path]:
    """Plan, render, and write the notes into the vault. Returns the written file paths.

    Raises ``ExportCollisionError`` for a destination conflict and ``ValueError`` for a path
    outside the vault.
    """
    root = _resolve_directory(vault_root, str(vault_root))
    # Keep index selection and link accumulation together across concurrent app requests.
    with _EXPORT_LOCK:
        writes = _plan_writes(root, build_plan(sources, strategies))
        for write in writes:
            _write_note(root, write)
    return [write.dest for write in writes]


def _directory_identity(root: Path, directory: Path) -> tuple[int, int]:
    if not directory.is_relative_to(root):
        raise ValueError("Copy destination escapes the vault.")
    if _resolve_directory(directory, str(directory.relative_to(root))) != directory:
        raise ExportCollisionError("The copy destination must be inside ordinary folders.")
    try:
        info = directory.lstat()
        if not S_ISDIR(info.st_mode):
            raise ExportCollisionError("The copy destination must be inside ordinary folders.")
        path = directory
        while True:
            if path.is_symlink() or path.is_junction():
                raise ExportCollisionError("The copy destination must be inside ordinary folders.")
            if path == root:
                break
            path = path.parent
    except OSError:
        raise ExportCollisionError("The copy destination folder is unavailable.") from None
    return info.st_dev, info.st_ino


def _read_conflicting_note(root: Path, original: Path) -> tuple[str, tuple[int, int]]:
    try:
        before = original.lstat()
        if not S_ISREG(before.st_mode) or before.st_size > _PREVIEW_BYTE_LIMIT:
            raise _collision(root, original, "is not a readable Markdown file within the preview limit")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        flags |= getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(original, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            identity = (opened.st_dev, opened.st_ino)
            version = (opened.st_size, opened.st_mtime_ns)
            if not S_ISREG(opened.st_mode) or (before.st_dev, before.st_ino) != identity:
                raise _collision(root, original, "changed before it could be read")
            data = stream.read(_PREVIEW_BYTE_LIMIT + 1)
            after = os.fstat(stream.fileno())
        current = original.lstat()
        if (
            len(data) > _PREVIEW_BYTE_LIMIT
            or version != (after.st_size, after.st_mtime_ns)
            or not S_ISREG(current.st_mode)
            or identity != (current.st_dev, current.st_ino)
            or version != (current.st_size, current.st_mtime_ns)
        ):
            raise _collision(root, original, "changed before it could be read")
        return data.decode("utf-8"), identity
    except (OSError, UnicodeDecodeError):
        raise _collision(root, original, "cannot be read as Markdown") from None


def _available_copy(root: Path, original: Path) -> Path:
    # Leave space for the suffix even when the source has a long Unicode name.
    stem = original.stem.encode("utf-8")[:230].decode("utf-8", errors="ignore")
    for number in range(1, 1000):
        suffix = " (copy)" if number == 1 else f" (copy {number})"
        candidate = original.with_name(f"{stem}{suffix}.md")
        if not _occupied(candidate):
            return candidate
    raise _collision(root, original, "has no available copy filename")


def _plan_conflict_copy(root: Path, source: NoteSource) -> _CopyPlan:
    relative = build_plan([source], [])[0].dest_path
    if relative.is_absolute() or ".." in relative.parts or any("\\" in part or ":" in part for part in relative.parts):
        raise ValueError(f"Note path escapes the vault: {relative}")
    original = _destination(root, relative)
    if original != root.joinpath(*relative.parts):
        raise ExportCollisionError("The copy destination must be inside ordinary folders.")
    directory_id = _directory_identity(root, original.parent)
    existing, original_id = _read_conflicting_note(root, original)
    if _directory_identity(root, original.parent) != directory_id:
        raise _collision(root, original, "changed before it could be read")
    if _is_unedited_transcript(existing, source):
        raise _collision(root, original, "no longer has a transcript conflict")
    generated = _render_content(_environment(), source)
    if len(generated.encode("utf-8")) > _PREVIEW_BYTE_LIMIT:
        raise _collision(root, original, "exceeds the Markdown preview limit")
    destination = _available_copy(root, original)
    fingerprint = json.dumps([str(original), str(destination), directory_id, original_id, existing, generated])
    token = sha256(fingerprint.encode("utf-8")).hexdigest()
    return _CopyPlan(original, destination, existing, generated, token, directory_id)


def preview_export_conflict(source: NoteSource, vault_root: str | Path) -> ExportConflictPreview:
    """Read the real notes and propose a filename without writing files."""
    root = _resolve_directory(Path(vault_root), str(vault_root))
    with _EXPORT_LOCK:
        plan = _plan_conflict_copy(root, source)
    existing_lines = plan.existing.splitlines()
    generated_lines = plan.generated.splitlines()
    diff = None
    if max(len(existing_lines), len(generated_lines)) <= _DIFF_LINE_LIMIT:
        diff = "\n".join(list(unified_diff(existing_lines, generated_lines, lineterm=""))[2:])
    return ExportConflictPreview(
        plan.original.relative_to(root).as_posix(),
        plan.destination.relative_to(root).as_posix(),
        plan.existing,
        plan.generated,
        diff,
        plan.token,
        str(vault_root),
    )


def save_export_copy(source: NoteSource, vault_root: Path, preview_token: str) -> Path:
    """Create the exact reviewed transcript at the proposed path if it is still free."""
    root = _resolve_directory(vault_root, str(vault_root))
    with _EXPORT_LOCK:
        plan = _plan_conflict_copy(root, source)
        if plan.token != preview_token or _directory_identity(root, plan.destination.parent) != plan.directory_id:
            raise ExportCollisionError("The export changed since the comparison. Refresh it before saving a copy.")
        try:
            with os.fdopen(_open_copy(plan), "wb") as stream:
                if _directory_identity(root, plan.destination.parent) != plan.directory_id:
                    raise ExportCollisionError("The copy destination folder changed. Refresh the comparison.")
                stream.write(plan.generated.encode("utf-8"))
        except OSError:
            raise _collision(root, plan.destination, "could not be saved") from None
    return plan.destination


def _open_copy(plan: _CopyPlan) -> int:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    if os.open not in os.supports_dir_fd:
        return os.open(plan.destination, flags, 0o600)

    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    parent = os.open(plan.destination.parent, directory_flags)
    try:
        info = os.fstat(parent)
        if (info.st_dev, info.st_ino) != plan.directory_id:
            raise ExportCollisionError("The copy destination folder changed. Refresh the comparison.")
        return os.open(plan.destination.name, flags, 0o600, dir_fd=parent)
    finally:
        os.close(parent)
