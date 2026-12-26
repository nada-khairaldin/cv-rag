"""Chunk provenance shared by the fixed-size and section-aware strategies."""

from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from ..parsing import PAGE_BREAK
from ..parsing.sections import Section


@dataclass(frozen=True)
class Chunk:
    """A verbatim slice of cleaned text with zero-based, half-open offsets."""

    document_id: int | str | None
    chunk_index: int
    strategy: Literal["fixed_size", "sections"]
    start: int
    end: int
    pages: tuple[int, ...]
    content: str
    size: int
    size_unit: Literal["characters"] = "characters"
    section_index: int | None = None
    section_name: str | None = None
    section_heading: str | None = None


def _validate_size(size: int, parameter: str) -> None:
    if type(size) is not int or size <= 0:
        raise ValueError(f"{parameter} must be a positive integer")


def _build_chunks(
    text: str,
    spans: Iterable[tuple[int, int, int | None, Section | None]],
    *,
    document_id: int | str | None,
    strategy: Literal["fixed_size", "sections"],
) -> list[Chunk]:
    breaks = [offset for offset, character in enumerate(text) if character == PAGE_BREAK]
    chunks = []
    for start, end, section_index, section in spans:
        content = text[start:end]
        page = bisect_left(breaks, start) + 1
        pages = tuple(
            number
            for number, piece in enumerate(content.split(PAGE_BREAK), start=page)
            if piece.strip()
        )
        if not pages:
            continue
        chunks.append(
            Chunk(
                document_id=document_id,
                chunk_index=len(chunks),
                strategy=strategy,
                start=start,
                end=end,
                pages=pages,
                content=content,
                size=len(content),
                section_index=section_index,
                section_name=section.name if section else None,
                section_heading=(section.heading or None) if section else None,
            )
        )
    return chunks
