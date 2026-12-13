"""Export writes mirrored notes and wikilinks indexes into the vault."""

from __future__ import annotations

import os
from pathlib import Path
from stat import S_IMODE

import pytest

from marginalia.export.service import ExportCollisionError, export_notes, preview_export_conflict, save_export_copy
from marginalia.structure.mapper import NoteSource


def _symlink(link: Path, target: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        pytest.skip("Creating symlinks requires an additional Windows privilege")


def test_export_writes_mirror_and_wikilinks(tmp_path) -> None:
    vault = tmp_path / "vault"
    sources = [NoteSource(name="notes", source_rel_dir="journal", pages_markdown=["# Day 1", "more"])]

    written = export_notes(sources, ["mirror", "wikilinks"], vault)

    note = vault / "journal" / "notes.md"
    index = vault / "journal" / "journal.md"
    assert note in written
    assert index in written

    note_text = note.read_text(encoding="utf-8")
    assert "source: journal/notes" in note_text
    assert "## Page 1" in note_text
    assert "## Page 2" in note_text
    assert "# Day 1" in note_text

    assert "[[notes]]" in index.read_text(encoding="utf-8")


def test_export_mirror_only_skips_index(tmp_path) -> None:
    vault = tmp_path / "vault"
    sources = [NoteSource(name="a", source_rel_dir="", pages_markdown=["x"])]
    written = export_notes(sources, ["mirror"], vault)
    assert written == [vault / "a.md"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes are not enforced on Windows")
@pytest.mark.parametrize("use_dir_fd", [False, True])
def test_export_copy_is_readable_and_writable_only_by_owner(tmp_path, monkeypatch, use_dir_fd: bool) -> None:
    if not use_dir_fd:
        monkeypatch.setattr(os, "supports_dir_fd", set())
    elif os.open not in os.supports_dir_fd:
        pytest.skip("This OS does not support a directory descriptor for opening files")
    original = tmp_path / "lecture.md"
    original.write_bytes(b"# Original\n")
    source = NoteSource(name="lecture", source_rel_dir="", pages_markdown=["New transcript"])
    preview = preview_export_conflict(source, tmp_path)

    previous_umask = os.umask(0)
    try:
        copy = save_export_copy(source, tmp_path, preview.token)
    finally:
        os.umask(previous_umask)

    assert S_IMODE(copy.stat().st_mode) == 0o600
    assert copy.read_bytes() == preview.generated.encode("utf-8")
    assert original.read_bytes() == b"# Original\n"


def test_wikilinks_index_merges_across_exports(tmp_path) -> None:
    """Exporting a second notebook into a folder keeps the first notebook's index link (BE-06)."""
    vault = tmp_path / "vault"
    export_notes([NoteSource(name="A", source_rel_dir="uni", pages_markdown=["a"])], ["wikilinks"], vault)
    export_notes([NoteSource(name="B", source_rel_dir="uni", pages_markdown=["b"])], ["wikilinks"], vault)

    index_text = (vault / "uni" / "uni.md").read_text(encoding="utf-8")
    assert "[[A]]" in index_text
    assert "[[B]]" in index_text


def test_eponymous_notebook_export_keeps_transcript_and_index_stable(tmp_path) -> None:
    vault = tmp_path / "vault"
    algebra = NoteSource(name="Algebra", source_rel_dir="Algebra", pages_markdown=["first transcript"])
    lesson = NoteSource(name="Leccion 2", source_rel_dir="Algebra", pages_markdown=["second transcript"])
    transcript = vault / "Algebra" / "Algebra.md"
    index = vault / "Algebra" / "Algebra (index).md"

    assert export_notes([algebra], ["wikilinks"], vault) == [transcript, index]
    transcript_bytes = transcript.read_bytes()
    assert b"first transcript" in transcript_bytes
    expected_note = vault / "Algebra" / "Leccion 2.md"
    assert export_notes([lesson], ["wikilinks"], vault) == [expected_note, index]
    assert export_notes([lesson], ["wikilinks"], vault) == [expected_note, index]

    assert transcript.read_bytes() == transcript_bytes
    assert "second transcript" in expected_note.read_text(encoding="utf-8")
    assert index.read_text(encoding="utf-8").splitlines()[1:-1] == ["- [[Algebra]]", "- [[Leccion 2]]"]


@pytest.mark.parametrize("legacy", [False, True])
def test_transcript_with_literal_index_markers_is_preserved(tmp_path, legacy: bool) -> None:
    quoted_index = "<!-- marginalia:folder-index -->\n- [[Example]]\n<!-- /marginalia:folder-index -->"
    original = NoteSource(name="Algebra", source_rel_dir="Algebra", pages_markdown=[quoted_index])
    if legacy:
        transcript = tmp_path / "Algebra" / "Algebra.md"
        transcript.parent.mkdir()
        transcript.write_bytes(
            f"---\nsource: Algebra/Algebra\npages: 1\n---\n\n## Page 1\n\n{quoted_index}\n\n".encode()
        )
    else:
        transcript = export_notes([original], ["mirror"], tmp_path)[0]
    transcript_bytes = transcript.read_bytes()

    next_lesson = NoteSource(name="Lecture", source_rel_dir="Algebra", pages_markdown=["reviewed"])
    index = export_notes([next_lesson], ["wikilinks"], tmp_path)[-1]

    assert transcript.read_bytes() == transcript_bytes
    assert index.name == "Algebra (index).md"
    assert index.read_text(encoding="utf-8").splitlines()[1:-1] == ["- [[Lecture]]"]


def test_transcript_with_edited_frontmatter_is_preserved_as_a_non_index(tmp_path) -> None:
    quoted_index = "<!-- marginalia:folder-index -->\n- [[Example]]\n<!-- /marginalia:folder-index -->"
    original = NoteSource(name="Algebra", source_rel_dir="Algebra", pages_markdown=[quoted_index])
    transcript = export_notes([original], ["mirror"], tmp_path)[0]
    edited = transcript.read_bytes().replace(b"pages: 1\n---\n", b"pages: 1\ntags:\n  - lecture\n---\n")
    transcript.write_bytes(edited)

    next_lesson = NoteSource(name="Lecture", source_rel_dir="Algebra", pages_markdown=["reviewed"])
    index = export_notes([next_lesson], ["wikilinks"], tmp_path)[-1]

    assert transcript.read_bytes() == edited
    assert index.name == "Algebra (index).md"
    assert index.read_text(encoding="utf-8").splitlines()[1:-1] == ["- [[Lecture]]"]


@pytest.mark.parametrize(
    ("prefix", "opener", "closer"),
    [
        ("# Markdown examples\n\n", "````markdown", "````"),
        ("# Markdown examples\n\n", "~~~ markdown", "~~~"),
        ("\ufeff", "```md", "```"),
        ("\ufeff", '<PRE class="example">', "</PRE>"),
        ("", "<div><pre>", "</pre></div>"),
        ("", '<div>\n    <pre\n      title="example > result">', "    </pre\n    >\n</div>"),
    ],
)
def test_user_note_with_index_example_is_preserved(tmp_path, prefix: str, opener: str, closer: str) -> None:
    folder = tmp_path / "Algebra"
    folder.mkdir()
    user_note = folder / "Algebra.md"
    example = (
        f"{prefix}{opener}\n"
        "<!-- marginalia:folder-index -->\n- [[Example]]\n<!-- /marginalia:folder-index -->\n"
        f"{closer}\n"
    ).encode()
    user_note.write_bytes(example)

    lecture = NoteSource(name="Lecture", source_rel_dir="Algebra", pages_markdown=["reviewed"])
    index = export_notes([lecture], ["wikilinks"], tmp_path)[-1]

    assert user_note.read_bytes() == example
    assert index.name == "Algebra (index).md"
    assert index.read_text(encoding="utf-8").splitlines()[1:-1] == ["- [[Lecture]]"]


@pytest.mark.parametrize(("opener", "closer"), [("```md", "```"), ("<div>\n<pre>", "</pre>\n</div>")])
def test_generated_index_reuses_markers_outside_code_examples(tmp_path, opener: str, closer: str) -> None:
    first = NoteSource(name="Lecture", source_rel_dir="Algebra", pages_markdown=["reviewed"])
    index = export_notes([first], ["wikilinks"], tmp_path)[-1]
    original = index.read_bytes()
    example_markdown = (
        f"\ufeff{opener}\n<!-- marginalia:folder-index -->\n- [[Example]]\n"
        f"<!-- /marginalia:folder-index -->\n<!-- marginalia:transcript -->\n{closer}\n\n"
    ).encode()
    index.write_bytes(example_markdown + original)
    second = NoteSource(name="Second", source_rel_dir="Algebra", pages_markdown=["reviewed"])

    assert export_notes([second], ["wikilinks"], tmp_path)[-1] == index
    expected = original.replace(b"- [[Lecture]]\n", b"- [[Lecture]]\n- [[Second]]\n")
    assert index.read_bytes() == example_markdown + expected


@pytest.mark.parametrize("newlines_only", [False, True])
def test_modified_transcript_is_preserved_before_any_export_writes(tmp_path, newlines_only: bool) -> None:
    source = NoteSource(name="Lecture", source_rel_dir="Algebra", pages_markdown=["original"])
    note = export_notes([source], ["mirror"], tmp_path)[0]
    original = note.read_bytes()
    assert b"<!-- marginalia:transcript sha256=" in original
    assert export_notes([source], ["mirror"], tmp_path) == [note]
    assert note.read_bytes() == original
    updated = NoteSource(name="Lecture", source_rel_dir="Algebra", pages_markdown=["updated"])
    assert export_notes([updated], ["mirror"], tmp_path) == [note]
    refreshed = note.read_bytes()
    assert b"updated" in refreshed
    assert refreshed != original
    edited = refreshed.replace(b"\n", b"\r\n") if newlines_only else refreshed + b"# Obsidian annotation\n"
    note.write_bytes(edited)

    with pytest.raises(ExportCollisionError, match=r"Algebra/Lecture\.md"):
        export_notes([source], ["wikilinks"], tmp_path)

    assert note.read_bytes() == edited
    assert list(note.parent.iterdir()) == [note]


def test_eponymous_notebook_cannot_take_existing_index_path(tmp_path) -> None:
    vault = tmp_path / "vault"
    lesson = NoteSource(name="Leccion 2", source_rel_dir="Algebra", pages_markdown=["lesson transcript"])
    algebra = NoteSource(name="Algebra", source_rel_dir="Algebra", pages_markdown=["algebra transcript"])
    transcript, index = export_notes([lesson], ["wikilinks"], vault)
    transcript_bytes = transcript.read_bytes()
    index_bytes = index.read_bytes()

    with pytest.raises(ExportCollisionError, match=r"Algebra/Algebra\.md"):
        export_notes([algebra], ["wikilinks"], vault)

    assert transcript.read_bytes() == transcript_bytes
    assert index.read_bytes() == index_bytes
    assert sorted(path.name for path in index.parent.iterdir()) == ["Algebra.md", "Leccion 2.md"]


def test_export_preserves_unmanaged_index_and_reuses_suffix_when_primary_frees(tmp_path) -> None:
    folder = tmp_path / "Algebra"
    folder.mkdir()
    user_note = folder / "Algebra.md"
    user_text = b"- [[Hand-written links look like the legacy index]]\r\n"
    user_note.write_bytes(user_text)
    lesson = NoteSource(name="Leccion 1", source_rel_dir="Algebra", pages_markdown=["first"])
    first_writes = export_notes([lesson], ["wikilinks"], tmp_path)

    index = folder / "Algebra (index).md"
    assert first_writes[-1] == index
    assert user_note.read_bytes() == user_text
    user_note.rename(folder / "Reading list.md")
    surrounding_text = b"# Topic\r\n\r\n"
    trailing_text = b"\r\nMy [[private note]] stays here.\r\n"
    index.write_bytes(surrounding_text + index.read_bytes() + trailing_text)

    next_lesson = NoteSource(name="Leccion 2", source_rel_dir="Algebra", pages_markdown=["second"])
    assert export_notes([next_lesson], ["wikilinks"], tmp_path)[-1] == index
    assert not user_note.exists()
    merged = index.read_bytes()
    assert merged.startswith(surrounding_text)
    assert merged.endswith(trailing_text)
    assert merged.count(b"[[private note]]") == 1
    assert b"- [[Leccion 1]]\n- [[Leccion 2]]\n" in merged


def test_parent_index_links_to_selected_child_index(tmp_path) -> None:
    nested = NoteSource(name="Algebra", source_rel_dir="Math/Algebra", pages_markdown=["nested"])
    lecture = NoteSource(name="Lecture", source_rel_dir="Math", pages_markdown=["top-level"])
    export_notes([nested], ["wikilinks"], tmp_path)
    export_notes([lecture], ["wikilinks"], tmp_path)

    index_text = (tmp_path / "Math" / "Math.md").read_text(encoding="utf-8")
    assert index_text.splitlines()[1:-1] == ["- [[Math/Algebra/Algebra (index)|Algebra]]", "- [[Lecture]]"]


def test_occupied_index_candidates_abort_before_writing_transcript(tmp_path) -> None:
    folder = tmp_path / "Algebra"
    folder.mkdir()
    preferred = folder / "Algebra.md"
    suffixed = folder / "Algebra (index).md"
    preferred.write_bytes(b"# My topic\r\n")
    suffixed.write_bytes(b"- [[Legacy list]]\r\n")
    lesson = NoteSource(name="Lecture", source_rel_dir="Algebra", pages_markdown=["never written"])

    with pytest.raises(ExportCollisionError, match=r"Algebra/Algebra\.md.+Algebra \(index\)\.md"):
        export_notes([lesson], ["wikilinks"], tmp_path)

    assert sorted(folder.iterdir()) == sorted((preferred, suffixed))
    assert preferred.read_bytes() == b"# My topic\r\n"
    assert suffixed.read_bytes() == b"- [[Legacy list]]\r\n"


@pytest.mark.parametrize("link_target", ["outside", "circular"])
def test_unsafe_preferred_index_uses_safe_fallback(tmp_path, link_target: str) -> None:
    vault = tmp_path / "vault"
    folder = vault / "Algebra"
    folder.mkdir(parents=True)
    outside = tmp_path / "outside.md"
    outside_bytes = b"<!-- marginalia:folder-index -->\n- [[Existing]]\n<!-- /marginalia:folder-index -->\n"
    outside.write_bytes(outside_bytes)
    preferred = folder / "Algebra.md"
    target = outside if link_target == "outside" else preferred
    _symlink(preferred, target)
    lesson = NoteSource(name="Lecture", source_rel_dir="Algebra", pages_markdown=["reviewed"])
    fallback = folder / "Algebra (index).md"

    assert export_notes([lesson], ["wikilinks"], vault) == [folder / "Lecture.md", fallback]
    assert fallback.read_text(encoding="utf-8").splitlines()[1:-1] == ["- [[Lecture]]"]
    assert preferred.is_symlink()
    assert outside.read_bytes() == outside_bytes


def test_unsafe_fallback_does_not_block_safe_preferred_index(tmp_path) -> None:
    vault = tmp_path / "vault"
    folder = vault / "Algebra"
    folder.mkdir(parents=True)
    outside = tmp_path / "missing.md"
    fallback = folder / "Algebra (index).md"
    _symlink(fallback, outside)
    lesson = NoteSource(name="Lecture", source_rel_dir="Algebra", pages_markdown=["reviewed"])

    assert export_notes([lesson], ["wikilinks"], vault) == [folder / "Lecture.md", folder / "Algebra.md"]
    assert fallback.is_symlink()
    assert not outside.exists()


def test_internal_directory_symlink_keeps_export_inside_vault(tmp_path) -> None:
    folder = tmp_path / "Notes"
    folder.mkdir()
    _symlink(tmp_path / "Alias", folder, directory=True)
    lesson = NoteSource(name="Lecture", source_rel_dir="Alias", pages_markdown=["reviewed"])

    assert export_notes([lesson], ["wikilinks"], tmp_path) == [folder / "Lecture.md", folder / "Alias.md"]
    assert "reviewed" in (folder / "Lecture.md").read_text(encoding="utf-8")


def test_duplicate_transcript_destinations_abort_before_writing(tmp_path) -> None:
    vault = tmp_path / "vault"
    sources = [
        NoteSource(name="First", source_rel_dir="", pages_markdown=["first"]),
        NoteSource(name="Duplicate", source_rel_dir="", pages_markdown=["second"]),
        NoteSource(name="Duplicate", source_rel_dir="", pages_markdown=["third"]),
    ]

    with pytest.raises(ExportCollisionError, match=r"Duplicate\.md.+more than one output"):
        export_notes(sources, ["mirror"], vault)

    assert not vault.exists()


def test_file_and_folder_destinations_cannot_share_a_path(tmp_path) -> None:
    vault = tmp_path / "vault"
    sources = [
        NoteSource(name="Topic", source_rel_dir="", pages_markdown=["first"]),
        NoteSource(name="Nested", source_rel_dir="Topic.md", pages_markdown=["second"]),
    ]

    with pytest.raises(ExportCollisionError, match=r"occupied by a file"):
        export_notes(sources, ["mirror"], vault)

    assert not vault.exists()


def test_export_rejects_path_traversal(tmp_path) -> None:
    vault = tmp_path / "vault"
    outside = tmp_path / "outside.md"
    sources = [NoteSource(name="outside", source_rel_dir="../..", pages_markdown=["x"])]

    with pytest.raises(ValueError, match="escapes the vault"):
        export_notes(sources, ["mirror"], vault)

    assert not outside.exists()
