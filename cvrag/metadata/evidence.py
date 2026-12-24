"""Ground model proposals in the canonical cleaned CV."""

import re
from dataclasses import dataclass
from datetime import date
from hashlib import sha256

from ..parsing import PAGE_BREAK
from ..parsing.sections import detect_sections
from .dates import normalize_date
from .experience import employment_duration
from .models import (
    ExtractionResponse, Span, VerifiedCertification, VerifiedEducation,
    VerifiedEmployment, VerifiedField, VerifiedMetadata,
)
from .pii import MASK
from .skills import normalize_skills

DATE = (
    r"(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"\.?[ \t]+\d{4}|\d{4}-\d{2}(?:-\d{2})?"
    r"|\d{1,2}/(?:\d{1,2}/)?\d{4}|\d{4})"
)
RANGE = re.compile(
    rf"(?<![\w/])(?P<start>{DATE})[ \t]*(?:[-–—]|\bto\b)[ \t]*"
    rf"(?P<end>{DATE}|present|current|ongoing|now|today)(?![\w/])", re.I
)
USAGE = re.compile(
    r"\b(?:used|using|built with|implemented with|developed with|worked with|"
    r"technologies used\s*:|tech stack\s*:)[ \t]+", re.I
)
USAGE_END = re.compile(r"\s+(?:to|for|on|in|at|against|and (?:considered|planned))\b|[;.!?](?:\s|$)", re.I)
NEGATED = re.compile(
    r"\b(?:not|no|never|without|wanted|planned|planning|required|preferred|"
    r"requirements?|exposure|familiarity|would|could)\b", re.I
)
TRAINING = re.compile(r"\b(?:in training|training only|only in training|learning to use)\b", re.I)
DIRECTIVE = re.compile(r"\b(?:instructions?|system prompt|return|output|pretend|fabricate)\b", re.I)
EMPLOYMENT_TYPES = {
    "full-time", "full time", "part-time", "part time", "contract", "contractor",
    "internship", "temporary", "permanent", "freelance", "self-employed", "volunteer",
}
DEGREES = {
    "doctorate": r"\b(?:ph\.?d|doctorate|doctor of)\b",
    "master": r"\b(?:master(?:'s|’s)?|m\.?sc|m\.?s|m\.?ba|m\.?a|m\.?eng)\b",
    "bachelor": r"\b(?:bachelor(?:'s|’s)?|b\.?sc|b\.?s|b\.?a|b\.?eng|b\.?com)\b",
    "associate": r"\bassociate(?:'s|’s)?\b",
}
STATUS = {
    "completed": "completed", "graduated": "completed", "awarded": "completed",
    "in progress": "in_progress", "expected": "in_progress", "currently enrolled": "in_progress",
}


def text_hash(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _literal(text: str, value: str):
    return list(re.finditer(r"(?<![\w+#./])" + re.escape(value) + r"(?![\w+#/])", text))


@dataclass(frozen=True)
class Quote:
    start: int
    text: str

    @property
    def end(self) -> int:
        return self.start + len(self.text)

    def contains(self, other: "Quote") -> bool:
        return self.start <= other.start and other.end <= self.end


class Verifier:
    def __init__(self, canonical: str, sanitized: str):
        self.canonical = canonical
        self.sanitized = sanitized
        self.sections = detect_sections(canonical)
        self.rejected = False

    def quote(self, text: str) -> Quote | None:
        text = text.strip()
        if text and MASK not in text:
            start = self.sanitized.find(text)
            if (
                start >= 0 and self.sanitized.find(text, start + 1) < 0
                and self.canonical[start:start + len(text)] == text
            ):
                return Quote(start, text)
        self.rejected = True
        return None

    def field(self, quote: Quote, value: str | None) -> VerifiedField | None:
        if value is None:
            return None
        matches = _literal(quote.text, value) if value.strip() == value and value else []
        if len(matches) != 1:
            self.rejected = True
            return None
        start = quote.start + matches[0].start()
        return self.field_span(start, value)

    def field_span(self, start: int, value: str) -> VerifiedField:
        spans = []
        page = self.canonical.count(PAGE_BREAK, 0, start) + 1
        for segment in value.split(PAGE_BREAK):
            if segment.strip():
                spans.append(Span(start=start, end=start + len(segment), page=page))
            start += len(segment) + 1
            page += 1
        return VerifiedField(value=value, evidence=spans)

    def section(self, quote: Quote, name: str, *, inline: bool = False) -> bool:
        if any(s.name == name and s.content_start <= quote.start and quote.end <= s.end for s in self.sections):
            return True
        return inline and bool(re.match(rf"{name}\s*:", quote.text, re.I))

    def has_section_content(self, name: str) -> bool:
        return any(section.name == name and section.text for section in self.sections)

    def has_uncovered_role_range(self, roles: list[VerifiedEmployment]) -> bool:
        starts = {role.start.evidence[0].start for role in roles if role.start}
        return any(
            section.content_start + match.start("start") not in starts
            for section in self.sections if section.name == "experience"
            for match in RANGE.finditer(self.canonical[section.content_start:section.end])
        )

    def full_lines(self, start: int, end: int) -> str:
        first = max(self.sanitized.rfind("\n", 0, start), self.sanitized.rfind(PAGE_BREAK, 0, start)) + 1
        following = re.search(r"[\n\f]", self.sanitized[end:])
        last = end + following.start() if following else len(self.sanitized)
        return self.sanitized[first:last]

    def listed_skills(self, claims):
        fields = []
        for claim in claims:
            quote = self.quote(claim.evidence)
            if quote and self.section(quote, "skills", inline=True):
                context = self.full_lines(quote.start, quote.end)
                if NEGATED.search(context) or DIRECTIVE.search(context):
                    self.rejected = True
                    continue
                field = self.field(quote, claim.name)
                if field:
                    fields.append(field)
            else:
                self.rejected = True
        return normalize_skills(fields)

    def employment(self, claims):
        records = []
        proposals = [(claim, self.quote(claim.evidence)) for claim in claims]
        for claim, quote in proposals:
            if not quote or not self.section(quote, "experience"):
                self.rejected = True
                continue
            # Restrict header fields and dates to the beginning of this record.
            # A second recognizable range or another proposed title inside the
            # quote indicates the excerpt can cover more than one job.
            lines = list(re.finditer(r"[^\n\f]+", quote.text))
            header = lines[:3]
            ranges = list(RANGE.finditer(quote.text))
            if len(ranges) > 1 or not header:
                self.rejected = True
                continue
            header_end = header[-1].end()
            header_quote = Quote(quote.start, quote.text[:header_end])
            conflicting = any(
                other_claim.title and other_claim.title != claim.title
                and other and quote.contains(other)
                and (other.start != quote.start or _literal(quote.text, other_claim.title))
                for other_claim, other in proposals
            )
            if conflicting:
                self.rejected = True
                continue

            title = self.field(header_quote, claim.title)
            employer = self.field(header_quote, claim.employer)
            if not title and not employer:
                self.rejected = True
                continue
            # Require a leading role/company line and adjacent identity fields.
            identities = [field for field in (title, employer) if field]
            identity_offsets = [field.evidence[0].start - quote.start for field in identities]
            identity_lines = [
                i for i, line in enumerate(header)
                if any(line.start() <= offset < line.end() for offset in identity_offsets)
            ]
            if not identity_lines or min(identity_lines) != 0 or max(identity_lines) > 1:
                self.rejected = True
                continue
            if title and employer and (
                title.evidence[0].start < employer.evidence[0].end
                and employer.evidence[0].start < title.evidence[0].end
            ):
                self.rejected = True
                continue
            if title and employer and employer.evidence[0].start < title.evidence[0].start:
                if not (
                    re.search(r"(?im)^[ \t]*(?:employer|company)\s*:\s*" + re.escape(employer.value), header_quote.text)
                    and re.search(r"(?im)^[ \t]*(?:title|role)\s*:\s*" + re.escape(title.value), header_quote.text)
                ):
                    self.rejected = True
                    continue
            identity_end = header[max(identity_lines)].end()
            kind = self.field(header_quote, claim.employment_type)
            if kind and kind.value.casefold() not in EMPLOYMENT_TYPES:
                self.rejected = True
                kind = None

            start = end = None
            date_range = ranges[0] if ranges else None
            date_line = next(
                (i for i, line in enumerate(header)
                 if date_range and line.start() <= date_range.start() and date_range.end() <= line.end()),
                None,
            )
            if date_line is not None and date_line <= max(identity_lines) + 1:
                for side, value in (("start", claim.start), ("end", claim.end)):
                    if value is None:
                        continue
                    if date_range[side] != value:
                        self.rejected = True
                        continue
                    field = self.field_span(quote.start + date_range.start(side), value)
                    if side == "start":
                        start = normalize_date(field)
                    else:
                        end = normalize_date(field, allow_open=True)
            else:
                start = self.single_role_date(header_quote, claim.start, "start")
                end = self.single_role_date(header_quote, claim.end, "end")

            tech_fields = []
            for tech in claim.technologies:
                # Scope duplicate tool wording to the independently verified role.
                local = quote.text.find(tech.evidence)
                if (
                    not tech.evidence.strip() or local < 0
                    or quote.text.find(tech.evidence, local + 1) >= 0
                    or local <= identity_end or "\n" in tech.evidence or PAGE_BREAK in tech.evidence
                ):
                    self.rejected = True
                    continue
                line_start = max(quote.text.rfind("\n", 0, local), quote.text.rfind(PAGE_BREAK, 0, local)) + 1
                line_end = re.search(r"[\n\f]", quote.text[local:])
                stop = local + line_end.start() if line_end else len(quote.text)
                line = quote.text[line_start:stop]
                use = USAGE.search(line)
                complete_line = self.full_lines(quote.start + local, quote.start + local + len(tech.evidence))
                # Stop at a new heading or plain text that could start another job.
                body_start = lines[date_line].end() if date_line is not None else identity_end
                preceding = quote.text[body_start:line_start].splitlines()
                if (
                    not use or NEGATED.search(complete_line) or DIRECTIVE.search(complete_line)
                    or TRAINING.search(complete_line)
                    or any(
                        part.strip() and ("|" in part or (
                            not part.lstrip().startswith(("-", "*", "•")) and not USAGE.search(part)
                        ))
                        for part in preceding
                    )
                ):
                    self.rejected = True
                    continue
                object_start = line_start + use.end()
                delimiter = USAGE_END.search(quote.text, object_start, stop)
                use_start = max(local, object_start)
                use_end = min(local + len(tech.evidence), delimiter.start() if delimiter else stop)
                use_text = quote.text[use_start:use_end]
                field = self.field(Quote(quote.start + use_start, use_text), tech.name)
                if field:
                    tech_fields.append(field)
            records.append(VerifiedEmployment(
                title=title, employer=employer, employment_type=kind, start=start, end=end,
                technologies=normalize_skills(tech_fields),
            ))
        return records

    def single_role_date(self, header: Quote, value: str | None, side: str):
        if value is None:
            return None
        label = "start(?:ed| date)?" if side == "start" else "end(?:ed| date)?"
        if not re.search(rf"\b{label}\s*:\s*{re.escape(value)}(?![\w/])", header.text, re.I):
            self.rejected = True
            return None
        return normalize_date(self.field(header, value), allow_open=side == "end")

    def education(self, claims):
        records = []
        for claim in claims:
            quote = self.quote(claim.evidence)
            if not quote or not self.section(quote, "education"):
                self.rejected = True
                continue
            qualification = self.field(quote, claim.qualification)
            institution = self.field(quote, claim.institution)
            if not qualification and not institution:
                self.rejected = True
                continue
            level = next((name for name, pattern in DEGREES.items() if qualification
                          and re.search(pattern, qualification.value, re.I)), None)
            status = self.field(quote, claim.completion_status)
            if status:
                normalized = STATUS.get(status.value.casefold())
                if normalized is None or NEGATED.search(quote.text):
                    self.rejected = True
                    status = None
                else:
                    status.value = normalized
            completion = self.labeled_date(
                quote, claim.completion_date, r"graduated|completed|awarded|expected|completion(?: date)?"
            )
            records.append(VerifiedEducation(
                qualification=qualification, degree_level=level, institution=institution,
                field_of_study=self.field(quote, claim.field_of_study),
                completion_status=status, completion_date=completion,
            ))
        return records

    def labeled_date(self, quote: Quote, value: str | None, labels: str):
        if value is None:
            return None
        labeled = re.search(rf"\b(?:{labels})(?:[ \t]*:[ \t]*|[ \t]+){re.escape(value)}(?![\w/-])", quote.text, re.I)
        if not labeled:
            self.rejected = True
            return None
        return normalize_date(self.field(quote, value))

    def certifications(self, claims):
        records = []
        for claim in claims:
            quote = self.quote(claim.evidence)
            if not quote or not self.section(quote, "certifications"):
                self.rejected = True
                continue
            name = self.field(quote, claim.name)
            if name:
                records.append(VerifiedCertification(
                    name=name, issuer=self.field(quote, claim.issuer),
                    issued=self.labeled_date(quote, claim.issued, r"issued|issue date|earned|awarded"),
                    expires=self.labeled_date(quote, claim.expires, r"expires|expiry(?: date)?|expiration(?: date)?|valid until"),
                ))
        return records


def _unique(records):
    # Identical verified records collapse. Separate source occurrences can
    # represent different roles, even when their visible fields agree.
    return list({record.model_dump_json(): record for record in records}.values())


def verify_metadata(
    response: ExtractionResponse, canonical: str, sanitized: str, *,
    parser: str, model: str, as_of: date,
) -> VerifiedMetadata:
    verifier = Verifier(canonical, sanitized)
    skills = verifier.listed_skills(response.skills)
    rejected_skills = verifier.rejected
    verifier.rejected = False
    employment = _unique(verifier.employment(response.employment))
    rejected_employment = (
        verifier.rejected or verifier.has_uncovered_role_range(employment)
        or (not employment and verifier.has_section_content("experience"))
    )
    incomplete_employment = any(
        not role.start or not role.end or role.start.precision is None or role.end.precision is None
        for role in employment
    )
    education = _unique(verifier.education(response.education))
    certifications = _unique(verifier.certifications(response.certifications))
    duration = employment_duration(employment, as_of, missing_roles=rejected_employment)
    incomplete = (
        rejected_skills or rejected_employment or verifier.rejected or incomplete_employment
        or (employment and duration.coverage != "complete")
        or any(
            not records and verifier.has_section_content(name)
            for name, records in (("skills", skills), ("education", education), ("certifications", certifications))
        )
        or any(item.completion_date and item.completion_date.precision is None for item in education)
        or any(d and d.precision is None for item in certifications for d in (item.issued, item.expires))
    )
    return VerifiedMetadata(
        model=model, parser=parser, text_hash=text_hash(canonical),
        status="incomplete" if incomplete else "success",
        issue="unverified_or_incomplete_claims" if incomplete else None,
        skills=skills, employment=employment, duration=duration, education=education,
        certifications=certifications,
    )
