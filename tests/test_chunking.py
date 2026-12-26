"""Offline checks for chunk boundaries and source provenance."""

import pymupdf
import pytest

from cvrag.chunking.fixed_size import chunk_fixed_size
from cvrag.chunking.sections import chunk_by_sections
from cvrag.parsing.cleaning import clean_text
from cvrag.parsing.pymupdf_parser import parse_pdf
from cvrag.parsing.sections import detect_sections


def assert_source_slices(text, chunks, max_chars):
    covered = set()
    for index, chunk in enumerate(chunks):
        assert chunk.chunk_index == index
        assert 0 <= chunk.start < chunk.end <= len(text)
        assert chunk.content == text[chunk.start:chunk.end]
        assert chunk.size == len(chunk.content) <= max_chars
        assert chunk.size_unit == "characters"
        assert chunk.pages == tuple(sorted({
            text.count("\f", 0, offset) + 1
            for offset in range(chunk.start, chunk.end)
            if not text[offset].isspace()
        }))
        covered.update(range(chunk.start, chunk.end))
    assert all(offset in covered for offset, char in enumerate(text) if not char.isspace())


def test_fixed_size_boundaries_and_overlap():
    text = "ABCDEFGHIJK"
    chunks = chunk_fixed_size(text, 5, 2, document_id=41)
    assert [(c.start, c.end, c.content) for c in chunks] == [
        (0, 5, "ABCDE"), (3, 8, "DEFGH"), (6, 11, "GHIJK"),
    ]
    assert all(c.document_id == 41 and c.strategy == "fixed_size" for c in chunks)
    assert all(c.section_index is None and c.section_name is None for c in chunks)
    assert_source_slices(text, chunks, 5)


def test_fixed_size_includes_short_tail_and_counts_unicode_characters():
    text = "A\u00e9B-CD"
    chunks = chunk_fixed_size(text, 4, 1)
    assert [(c.start, c.end, c.content) for c in chunks] == [
        (0, 4, "A\u00e9B-"), (3, 6, "-CD"),
    ]
    assert_source_slices(text, chunks, 4)


def test_short_cv_and_sections_keep_headings_and_separator_text():
    text = "Example CV\nSkills\nPython\nEducation\nBSc Computing"
    fixed, = chunk_fixed_size(text)
    assert fixed.content == text
    chunks = chunk_by_sections(text, document_id="example")
    assert [(c.section_index, c.section_name, c.section_heading, c.content) for c in chunks] == [
        (0, "header", None, "Example CV\n"),
        (1, "skills", "Skills", "Skills\nPython\n"),
        (2, "education", "Education", "Education\nBSc Computing"),
    ]
    assert all(c.strategy == "sections" and c.document_id == "example" for c in chunks)
    assert "".join(c.content for c in chunks) == text
    assert_source_slices(text, chunks, 1000)


@pytest.mark.parametrize(("text", "size", "first"), [
    ("Built reports.\n\nMaintained tests.\nServed clients.", 26, "Built reports.\n\n"),
    ("- Built reports.\n- Maintained tests.", 24, "- Built reports.\n"),
    ("Built reports. Maintained tests.", 22, "Built reports. "),
    ("Kept records for teams", 12, "Kept records"),
    ("abcdefghijklmnop", 6, "abcdef"),
])
def test_section_split_boundary_preferences_and_fallback(text, size, first):
    chunks = chunk_by_sections(text, max_chars=size)
    assert chunks[0].content == first
    assert all(c.section_name == "body" for c in chunks)
    assert "".join(c.content for c in chunks) == text
    assert_source_slices(text, chunks, size)


def test_oversized_cv_keeps_distinct_sections_and_repeatable_order():
    text = (
        "Skills\nPython and SQL\n"
        "Experience\n" + "- Built reports for operations.\n" * 100 +
        "Skills\nPostgreSQL\nEducation\nBSc Computing"
    )
    chunks = chunk_by_sections(text, max_chars=80)
    assert len(chunks) > 20
    sections = detect_sections(text)
    for chunk in chunks:
        section = sections[chunk.section_index]
        assert section.start <= chunk.start < chunk.end <= section.end
        assert chunk.section_name == section.name
    assert [c.section_index for c in chunks if c.section_name == "skills"] == [0, 2]
    assert "".join(c.content for c in chunks) == text
    assert_source_slices(text, chunks, 80)
    assert chunks == chunk_by_sections(text, max_chars=80)
    fixed = chunk_fixed_size(text, chunk_size=120, overlap=15)
    assert_source_slices(text, fixed, 120)
    assert fixed == chunk_fixed_size(text, chunk_size=120, overlap=15)


def test_real_pdf_cleaning_and_cross_page_attribution_skip_blank_pages():
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.new_page().insert_text((50, 50), "Experience\n- Built tools.")
        pdf.new_page()
        pdf.new_page().insert_text((50, 50), "- Updated reports.\nEducation\nBSc Computing")
        pdf.new_page()
        parsed = parse_pdf(pdf.tobytes())
    text = clean_text(parsed["text"])
    assert text == "\fExperience\n- Built tools.\f\f- Updated reports.\nEducation\nBSc Computing\f"
    fixed, = chunk_fixed_size(text)
    experience, education = chunk_by_sections(text)
    assert fixed.pages == experience.pages == (2, 4)
    assert education.pages == (4,)
    assert experience.content == "\fExperience\n- Built tools.\f\f- Updated reports.\n"
    assert_source_slices(text, [fixed], 1000)
    assert_source_slices(text, [experience, education], 1000)


@pytest.mark.parametrize("algorithm", [
    lambda text: chunk_fixed_size(text, chunk_size=1),
    lambda text: chunk_by_sections(text, max_chars=1),
])
def test_whitespace_windows_at_page_edges_are_skipped(algorithm):
    text = "\fA\f\fB\f"
    chunks = algorithm(text)
    assert [(c.start, c.end, c.pages, c.content) for c in chunks] == [
        (1, 2, (2,), "A"), (4, 5, (4,), "B"),
    ]
    assert_source_slices(text, chunks, 1)


def test_heading_only_sections_are_preserved_and_blank_documents_have_no_chunks():
    for blank in ("", "\t \n\f\f"):
        assert chunk_fixed_size(blank) == chunk_by_sections(blank) == []
    chunks = chunk_by_sections("Skills\nEducation")
    assert [(c.section_name, c.content) for c in chunks] == [
        ("skills", "Skills\n"), ("education", "Education"),
    ]


@pytest.mark.parametrize("size", [0, -1, 2.5, "10", True])
def test_invalid_sizes(size):
    with pytest.raises(ValueError, match="chunk_size"):
        chunk_fixed_size("Skills", chunk_size=size)
    with pytest.raises(ValueError, match="max_chars"):
        chunk_by_sections("Skills", max_chars=size)


@pytest.mark.parametrize("overlap", [-1, 5, 6, 1.5, True])
def test_invalid_overlap(overlap):
    with pytest.raises(ValueError, match="overlap"):
        chunk_fixed_size("Skills", chunk_size=5, overlap=overlap)
