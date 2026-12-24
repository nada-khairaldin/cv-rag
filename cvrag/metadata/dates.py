"""Conservative parsing of dates quoted from an English CV."""

import re
from calendar import month_abbr, month_name
from datetime import date

from .models import VerifiedDate, VerifiedField

MONTHS = {
    name.casefold(): number
    for names in (month_abbr, month_name)
    for number, name in enumerate(names)
    if name
}
MONTHS["sept"] = 9
OPEN = {"present", "current", "ongoing", "now", "today"}


def normalize_date(field: VerifiedField | None, *, allow_open: bool = False) -> VerifiedDate | None:
    if field is None:
        return None

    text = field.value.strip().casefold()
    iso = None
    precision = None
    if allow_open and text in OPEN:
        precision = "open"
    elif re.fullmatch(r"[1-9]\d{3}", text):
        iso, precision = text, "year"
    elif re.fullmatch(r"[1-9]\d{3}-\d{2}-\d{2}", text):
        try:
            iso, precision = date.fromisoformat(text).isoformat(), "day"
        except ValueError:
            pass
    else:
        named = re.fullmatch(r"([a-z]+)\.?\s+([1-9]\d{3})", text)
        numeric = re.fullmatch(r"(\d{1,2})/([1-9]\d{3})", text)
        iso_month = re.fullmatch(r"([1-9]\d{3})-(\d{2})", text)
        if named:
            month, year = MONTHS.get(named[1], 0), named[2]
        elif numeric:
            month, year = int(numeric[1]), numeric[2]
        elif iso_month:
            month, year = int(iso_month[2]), iso_month[1]
        else:
            month, year = 0, ""
        if 1 <= month <= 12:
            iso, precision = f"{year}-{month:02}", "month"

    return VerifiedDate(value=field.value, evidence=field.evidence, iso=iso, precision=precision)
