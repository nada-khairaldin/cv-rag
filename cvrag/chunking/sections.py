"""Section-aware windows over canonical cleaned CV text."""

import re

from ..parsing.sections import detect_sections
from . import Chunk, _build_chunks, _validate_size

# Try the strongest available boundary in the latter half of a window.
BOUNDARIES = (
    re.compile(r"\n[ \t]*\n"),
    re.compile(r"[\n\f]"),
    re.compile(r"(?<=[.!?])[ \t]+"),
    re.compile(r"\s"),
)


def _split_at(text: str, start: int, limit: int) -> int:
    earliest = start + (limit - start + 1) // 2
    for boundary in BOUNDARIES:
        last = None
        for match in boundary.finditer(text, start, limit):
            if match.end() >= earliest:
                last = match.end()
        if last is not None:
            return last
    return limit


def chunk_by_sections(
    text: str, max_chars: int = 1000, *, document_id: int | str | None = None
) -> list[Chunk]:
    """Keep sections and their headings, splitting oversized sections without overlap."""
    _validate_size(max_chars, "max_chars")

    def spans():
        for index, section in enumerate(detect_sections(text)):
            start = section.start
            while start < section.end:
                limit = min(start + max_chars, section.end)
                end = limit if limit == section.end else _split_at(text, start, limit)
                yield start, end, index, section
                start = end

    return _build_chunks(text, spans(), document_id=document_id, strategy="sections")
