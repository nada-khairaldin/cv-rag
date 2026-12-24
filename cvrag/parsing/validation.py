"""Validate the shared parser output without logging document contents."""

import math

from . import PAGE_BREAK
from .cleaning import NOISE_PATTERNS


def validate_parse_result(result: dict) -> dict:
    """Reject malformed results and documents with no usable CV text."""
    if not isinstance(result, dict):
        raise ValueError("Expected a parser result dictionary")
    parser = result.get("parser")
    text = result.get("text")
    count = result.get("page_count")
    seconds = result.get("parse_seconds")
    if not isinstance(parser, str) or not parser.strip():
        raise ValueError("Invalid parser name")
    if type(seconds) not in (int, float) or seconds < 0 or not math.isfinite(seconds):
        raise ValueError("Invalid parsing duration")
    if type(count) is not int or count < 1:
        raise ValueError("Invalid PDF page count")
    if not isinstance(text, str) or text.count(PAGE_BREAK) != count - 1:
        raise ValueError("Invalid text or inconsistent PDF page boundaries")

    # Require letters somewhere in the document, allowing individual blank pages.
    for line in text.splitlines():
        if any(pattern.match(line.strip()) for pattern in NOISE_PATTERNS):
            continue
        if any(char.isalpha() for char in line):
            return result
    raise ValueError("No usable CV text extracted")
