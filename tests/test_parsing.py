"""Offline parser contract and evidence provenance regressions."""

from types import SimpleNamespace
from unittest.mock import Mock

import pymupdf
import pytest

from cvrag.parsing import PAGE_BREAK
from cvrag.parsing.cleaning import clean_text
from cvrag.parsing.pymupdf_parser import parse_pdf
from cvrag.parsing.sections import detect_sections
from cvrag.parsing.validation import validate_parse_result


def pdf(*pages):
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page()
            if text:
                page.insert_text((50, 50), text)
        return doc.tobytes()


def test_single_column_cv():
    raw = "Summary\nData analyst\nSkills\nPython\nExperience\n2021 - 2024\n- Built reports."
    result = parse_pdf(pdf(raw))
    assert result["parser"] == "pymupdf"
    assert result["page_count"] == 1
    cleaned = clean_text(result["text"])
    assert cleaned == raw
    assert [s.name for s in detect_sections(cleaned)] == ["summary", "skills", "experience"]


def test_blank_pages_and_cross_page_evidence():
    result = parse_pdf(pdf("", "", "Experience\nEngineer", "", "- Built tools.\nSkills\nPython", ""))
    assert result["page_count"] == 6
    text = clean_text(result["text"])
    assert text == "\f\fExperience\nEngineer\f\f- Built tools.\nSkills\nPython\f"
    sections = detect_sections(text)
    experience, skills = sections
    assert "".join(text[s.start:s.end] for s in sections) == text
    assert experience.start == 0
    assert experience.end == skills.start == text.index("Skills")
    assert text[experience.content_start:experience.end] == "Engineer\f\f- Built tools.\n"
    assert experience.pages == [3, 4, 5]
    assert skills.pages == [5]
    assert text.count(PAGE_BREAK, 0, text.index("Built tools")) + 1 == 5


def test_legitimate_repeated_lines_survive_cleaning():
    repeated = "Experience\nEngineer\n- Built tools."
    result = parse_pdf(pdf(
        f"Example - CV\n{repeated}\nPage 1 of 2",
        f"Example - CV\n{repeated}\nPage 2 of 2",
    ))
    text = clean_text(result["text"])
    assert text == f"Example - CV\n{repeated}\f{repeated}"
    assert [s.name for s in detect_sections(text)] == ["header", "experience", "experience"]


@pytest.mark.parametrize("raw", ["", "  ", "Page 1 of 1", "123 ---"])
def test_unusable_pdf(raw):
    with pytest.raises(ValueError, match="No usable"):
        parse_pdf(pdf(raw))


VALID = dict(parser="pymupdf", text="Skills\nPython", page_count=1, parse_seconds=0.1)


@pytest.mark.parametrize("field", VALID)
def test_missing_field(field):
    result = VALID.copy()
    del result[field]
    with pytest.raises(ValueError):
        validate_parse_result(result)


@pytest.mark.parametrize("invalid", [
    {"page_count": 0}, {"page_count": True}, {"page_count": 2},
    {"text": "Python\f"}, {"text": None}, {"parser": " "},
    {"parse_seconds": -1}, {"parse_seconds": float("nan")}, {"parse_seconds": True},
])
def test_invalid_result(invalid):
    with pytest.raises(ValueError):
        validate_parse_result(VALID | invalid)


@pytest.fixture
def cloud(monkeypatch):
    # The shared config module also requires unrelated service settings.
    for name in ("POSTGRES_PASSWORD", "DRIVE_FOLDER_ID", "GOOGLE_APPLICATION_CREDENTIALS", "GEMINI_API_KEY"):
        monkeypatch.setenv(name, "unused")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    from cvrag.parsing import llamaparse_parser

    client = Mock()
    monkeypatch.setattr(llamaparse_parser.config, "LLAMA_CLOUD_API_KEY", "test")
    monkeypatch.setattr(llamaparse_parser, "LlamaCloud", client)
    return llamaparse_parser.parse_pdf, client.return_value.parsing.parse


def page(number, text, success=True):
    return SimpleNamespace(page_number=number, markdown=text, success=success)


@pytest.mark.parametrize("response", [
    None, SimpleNamespace(markdown=None), SimpleNamespace(markdown=SimpleNamespace()),
    *[SimpleNamespace(markdown=SimpleNamespace(pages=pages)) for pages in (
        None, [], [page(1, "Skills")], [page(1, "Skills"), page(2, None)],
        [page(1, "Skills"), page(2, "", False)], [page(2, "Skills"), page(1, "")],
        [page(1, ""), page(2, "")], [page(1, "Skills"), SimpleNamespace()],
    )],
])
def test_invalid_cloud_response(cloud, response):
    parse, request = cloud
    request.return_value = response
    with pytest.raises(ValueError):
        parse(pdf("Skills", ""))


def test_cloud_preserves_blank_page(cloud):
    parse, request = cloud
    pages = [page(1, ""), page(2, "## Skills\nPython")]
    request.return_value = SimpleNamespace(markdown=SimpleNamespace(pages=pages))
    result = parse(pdf("", "Skills\nPython"))
    assert result["page_count"] == 2
    assert result["text"] == "\f## Skills\nPython"
    section, = detect_sections(clean_text(result["text"]))
    assert section.name == "skills"
    assert section.pages == [2]
