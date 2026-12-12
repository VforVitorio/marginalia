"""Mapping strategies: project Scribe folders into Obsidian as notes and links.

Pure planning only — no file I/O, no templating, no knowledge of OCR or HTTP (docs/ARCHITECTURE.md §3).
A strategy turns a list of ``NoteSource`` into a list of ``NotePlan`` (where a note goes + what it holds).
Adding a strategy (tags, dataview) = one more function here; the export stage renders + writes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

Strategy = Literal["mirror", "wikilinks"]


@dataclass(frozen=True)
class NoteSource:
    """One notebook ready to export: its name, its source folder, and the per-page Markdown."""

    name: str
    source_rel_dir: str  # POSIX dir relative to the vault root; "" for the root
    pages_markdown: list[str]


@dataclass(frozen=True)
class NotePlan:
    """A transcript destination or a folder index with its notebook links and child folders."""

    dest_path: PurePosixPath  # relative to the vault root
    source: NoteSource | None = None
    links: tuple[str, ...] | None = None
    child_folders: tuple[PurePosixPath, ...] = ()


def mirror_plans(sources: list[NoteSource]) -> list[NotePlan]:
    """One note per notebook at the mirrored folder path (mirror is always applied)."""
    plans: list[NotePlan] = []
    for source in sources:
        dest = PurePosixPath(source.source_rel_dir) / f"{source.name}.md"
        plans.append(NotePlan(dest_path=dest, source=source))
    return plans


# ---------------------------------------------------------------------------
# wikilinks helpers — all pure, all deterministic
# ---------------------------------------------------------------------------


def _all_folders(sources: list[NoteSource]) -> set[str]:
    """Return every non-root folder implied by the sources, including ancestors.

    A notebook in ``a/b/c`` implies folders ``a``, ``a/b``, and ``a/b/c``.
    The vault root (``""``) is never included; it has no index note (issue #35).
    """
    folders: set[str] = set()
    for source in sources:
        rel = source.source_rel_dir
        if not rel:
            continue
        path = PurePosixPath(rel)
        # Walk from the deepest folder up to (but not including) the root.
        while path != path.parent:
            folders.add(str(path))
            path = path.parent
    return folders


def _notebooks_by_folder(sources: list[NoteSource]) -> dict[PurePosixPath, list[str]]:
    """Map each ``source_rel_dir`` to the notebook names directly inside it.

    The root folder (``""``) is included here so root notebooks still appear
    in the mirror output, even though no index note is created for it.
    """
    result: dict[PurePosixPath, list[str]] = {}
    for source in sources:
        result.setdefault(PurePosixPath(source.source_rel_dir), []).append(source.name)
    return result


def _children_by_folder(folders: set[str]) -> dict[PurePosixPath, list[PurePosixPath]]:
    """Map each folder to the vault-relative paths of its immediate child folders."""
    result: dict[PurePosixPath, list[PurePosixPath]] = {}
    for folder in folders:
        path = PurePosixPath(folder)
        result.setdefault(path.parent, []).append(path)
    return result


def folder_index_path(folder: PurePosixPath, *, suffixed: bool = False) -> PurePosixPath:
    """Return one of the two allowed index paths for a folder."""
    name = f"{folder.name} (index)" if suffixed else folder.name
    return folder / f"{name}.md"


def wikilinks_index_plans(sources: list[NoteSource]) -> list[NotePlan]:
    """One folder-index note per non-root folder, linking child folders and notebooks.

    Plans include intermediate folders. Child folder paths let the exporter link to the
    index destination it selects after inspecting the vault. Each group is sorted by name.
    """
    all_folders = _all_folders(sources)
    notebooks_by_folder = _notebooks_by_folder(sources)
    children_by_folder = _children_by_folder(all_folders)

    plans: list[NotePlan] = []
    for folder in sorted(all_folders):
        path = PurePosixPath(folder)
        direct_notebooks = tuple(sorted(notebooks_by_folder.get(path, [])))
        plans.append(
            NotePlan(
                dest_path=folder_index_path(path, suffixed=path.name in direct_notebooks),
                links=direct_notebooks,
                child_folders=tuple(sorted(children_by_folder.get(path, []))),
            )
        )

    return plans
