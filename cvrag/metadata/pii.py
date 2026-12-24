from __future__ import annotations


import re

from ..parsing.sections import detect_sections

MASK = "█"
PRIVATE = re.compile(
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}"
    r"|(?:https?://|www\.|(?:linkedin\.com|github\.com)/)[^\s\f]+"
    r"|(?<!\w)(?:\+?\d{1,3}[- .]?)?(?:\(\d{2,4}\)|\d{3})[- .]?\d{3,4}[- .]?\d{4}(?!\w)",
    re.IGNORECASE,
)
PRIVATE_LINE = re.compile(
    r"(?im)^[ \t]*(?:name|contact(?: information)?|phone|mobile|e-?mail|"
    r"(?:home |mailing )?address|birth(?:date| date)?|date of birth|dob|age|"
    r"nationality|citizenship|gender|sex|marital status|religion|race|ethnicity|"
    r"health|disability|passport|national id|ssn)\s*:[^\n\f]*"
)
INSTRUCTION_LINE = re.compile(
    r"(?im)^[^\n\f]*(?:ignore (?:all |any |the )?(?:previous|prior|above|system) "
    r"instructions|system prompt|developer message|"
    r"(?:output|return) (?:only )?(?:this|the following|fake|fabricated) (?:json|metadata))"
    r"[^\n\f]*"
)
STREET_LINE = re.compile(
    r"(?im)^[ \t]*\d{1,6}[ \t]+[^\n\f]{1,80}\b"
    r"(?:street|st|road|rd|avenue|ave|boulevard|blvd|lane|ln|drive|dr)\b[^\n\f]*"
)
NAME_LINE = re.compile(
    r"[^\W\d_]+(?:[.'’\-][^\W\d_]+)*\.?"
    r"(?:[ \t]+[^\W\d_]+(?:[.'’\-][^\W\d_]+)*\.?){1,4}"
)


def _mask(text: str) -> str:
    return "".join(char if char in "\n\f" else MASK for char in text)


def redact_pii(text: str) -> str:
    """Mask common personal details while keeping Python offsets unchanged."""
    sections = detect_sections(text)
    header_end = sections[0].end if sections[0].name == "header" else 0
    first = re.search(r"[^\s\f][^\n\f]*", text)
    if first:
        name = re.split(r"\s+[|–—-]\s+", first[0], maxsplit=1)[0].strip()
        if NAME_LINE.fullmatch(name) and (
            first.end() <= header_end
            or (sections[0].name == "body" and PRIVATE.search(text[:400]))
        ):
            # Also cover repeated copies of the same name elsewhere.
            text = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", lambda m: _mask(m[0]), text, flags=re.I)
    for section in reversed(sections):
        if section.name in {"header", "references"}:
            text = text[:section.start] + _mask(text[section.start:section.end]) + text[section.end:]
    for pattern in (PRIVATE_LINE, STREET_LINE, PRIVATE, INSTRUCTION_LINE):
        text = pattern.sub(lambda match: _mask(match[0]), text)
    return text
