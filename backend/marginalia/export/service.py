"""Render planned notes with Jinja2 and write them into the Obsidian vault.

The only place in the export path that touches the filesystem and the templates (docs/ARCHITECTURE.md
§10). It knows ``structure/`` and Jinja2 — nothing about OCR, jobs, or HTTP.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from stat import S_IMODE
from tempfile import NamedTemporaryFile
from threading import Lock

from jinja2 import Environment, FileSystemLoader

from marginalia.structure.mapper import NotePlan, NoteSource, Strategy, build_plan
from marginalia.structure.strategies import folder_index_path

_TEMPLATES_DIR = Path(__file__).parent / "templates"
_INDEX_BEGIN = "<!-- marginalia:folder-index -->"
_INDEX_END = "<!-- /marginalia:folder-index -->"
_INDEX_BLOCK = re.compile(
    rf"^{_INDEX_BEGIN}(?P<newline>\r?\n)(?P<links>(?:- \[\[[^\r\n]*\]\]\r?\n)*)^{_INDEX_END}(?=\r?$)",
    re.MULTILINE,
)
_EXPORT_LOCK = Lock()


class ExportCollisionError(Exception):
    """A destination is already occupied by another file or export output."""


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
    return template.render(source=_source_label(source), pages=source.pages_markdown)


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


def _destination(root: Path, relative: PurePosixPath) -> Path:
    path = root / str(relative)
    resolved = path.resolve()
    if resolved == root or not resolved.is_relative_to(root):
        raise ValueError(f"Note path escapes the vault: {relative}")
    # Preserve the last component if it is a link so preflight treats it as occupied.
    if path.is_symlink():
        return path.parent.resolve() / path.name
    return resolved


def _occupied(dest: Path) -> bool:
    return dest.is_symlink() or dest.exists()


def _read_markdown(dest: Path) -> str | None:
    if dest.is_symlink() or not dest.is_file():
        return None
    try:
        return dest.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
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


def _prepare_notebook(root: Path, dest: Path, source: NoteSource, env: Environment) -> _Write:
    previous = _read_markdown(dest)
    if _occupied(dest):
        lines = previous.splitlines() if previous is not None else []
        source_line = f"source: {_source_label(source)}"
        # Older transcripts already carry this header. Keep re-export working for the same source.
        if (
            len(lines) < 4
            or lines[:2] != ["---", source_line]
            or not lines[2].startswith("pages: ")
            or not lines[2].removeprefix("pages: ").isdigit()
            or lines[3] != "---"
        ):
            raise _collision(root, dest, "is occupied by a file other than this notebook's transcript")
    return _Write(dest, _render_content(env, source), previous)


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
        if markdown is None or markdown.count(_INDEX_BEGIN) != 1 or markdown.count(_INDEX_END) != 1:
            continue
        block = _INDEX_BLOCK.search(markdown)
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
    root = vault_root.resolve()
    # Keep index selection and link accumulation together across concurrent app requests.
    with _EXPORT_LOCK:
        writes = _plan_writes(root, build_plan(sources, strategies))
        for write in writes:
            _write_note(root, write)
    return [write.dest for write in writes]
