from __future__ import annotations


from datetime import date

from .models import EmploymentDuration, VerifiedEmployment


def _month_index(value: str) -> int:
    return int(value[:4]) * 12 + int(value[5:7]) - 1


def employment_duration(
    roles: list[VerifiedEmployment], as_of: date, *, missing_roles: bool = False
) -> EmploymentDuration:
    """Count calendar months touched, including the stated end/cutoff month."""
    cutoff = _month_index(as_of.isoformat())
    intervals = []
    for role in roles:
        start, end = role.start, role.end
        if not start or not end or start.precision not in {"month", "day"} or not start.iso:
            continue
        if end.precision == "open":
            last = cutoff
        elif end.precision in {"month", "day"} and end.iso:
            last = _month_index(end.iso)
            if start.precision == end.precision == "day" and start.iso > end.iso:
                continue
        else:
            continue
        first = _month_index(start.iso)
        if first <= last <= cutoff:
            intervals.append((first, last + 1))

    if not intervals:
        return EmploymentDuration(as_of=as_of.isoformat(), coverage="unknown")

    months = previous_end = 0
    for start, end in sorted(intervals):
        months += max(0, end - max(start, previous_end))
        previous_end = max(previous_end, end)

    complete = len(intervals) == len(roles) and not missing_roles
    return EmploymentDuration(
        months=months, as_of=as_of.isoformat(), coverage="complete" if complete else "partial"
    )
