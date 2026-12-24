"""Gemini response and verified storage contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CitedRecord(StrictModel):
    evidence: str = Field(min_length=1, max_length=3000)


class SkillClaim(CitedRecord):
    name: str = Field(min_length=1, max_length=150)


class EmploymentClaim(CitedRecord):
    title: str | None = None
    employer: str | None = None
    employment_type: str | None = None
    start: str | None = None
    end: str | None = None
    technologies: list[SkillClaim] = Field(default_factory=list, max_length=40)


class EducationClaim(CitedRecord):
    qualification: str | None = None
    field_of_study: str | None = None
    institution: str | None = None
    completion_status: str | None = None
    completion_date: str | None = None


class CertificationClaim(CitedRecord):
    name: str = Field(min_length=1, max_length=250)
    issuer: str | None = None
    issued: str | None = None
    expires: str | None = None


class ExtractionResponse(StrictModel):
    skills: list[SkillClaim] = Field(max_length=120)
    employment: list[EmploymentClaim] = Field(max_length=40)
    education: list[EducationClaim] = Field(max_length=30)
    certifications: list[CertificationClaim] = Field(max_length=40)


class Span(StrictModel):
    start: int
    end: int
    page: int


class VerifiedField(StrictModel):
    value: str
    evidence: list[Span]


class VerifiedDate(VerifiedField):
    precision: Literal["year", "month", "day", "open"] | None
    iso: str | None


class VerifiedSkill(StrictModel):
    canonical_name: str
    key: str
    mentions: list[VerifiedField]


class VerifiedEmployment(StrictModel):
    title: VerifiedField | None
    employer: VerifiedField | None
    employment_type: VerifiedField | None
    start: VerifiedDate | None
    end: VerifiedDate | None
    technologies: list[VerifiedSkill]


class VerifiedEducation(StrictModel):
    qualification: VerifiedField | None
    degree_level: str | None
    field_of_study: VerifiedField | None
    institution: VerifiedField | None
    completion_status: VerifiedField | None
    completion_date: VerifiedDate | None


class VerifiedCertification(StrictModel):
    name: VerifiedField
    issuer: VerifiedField | None
    issued: VerifiedDate | None
    expires: VerifiedDate | None


class EmploymentDuration(StrictModel):
    months: int | None = None
    as_of: str
    coverage: Literal["unknown", "partial", "complete"]


class VerifiedMetadata(StrictModel):
    extraction_version: int = 1
    model: str
    document_id: int | None = None
    parser: Literal["pymupdf", "llamaparse"]
    text_hash: str
    status: Literal["success", "incomplete", "failed"]
    issue: str | None = None
    skills: list[VerifiedSkill] = Field(default_factory=list)
    employment: list[VerifiedEmployment] = Field(default_factory=list)
    duration: EmploymentDuration
    education: list[VerifiedEducation] = Field(default_factory=list)
    certifications: list[VerifiedCertification] = Field(default_factory=list)
