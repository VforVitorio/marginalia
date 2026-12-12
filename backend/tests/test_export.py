"""Export writes mirrored notes and wikilinks indexes into the vault."""

from __future__ import annotations

import pytest

from marginalia.export.service import ExportCollisionError, export_notes
from marginalia.structure.mapper import NoteSource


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
