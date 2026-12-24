from __future__ import annotations


from datetime import date
from hashlib import sha256
from pathlib import Path

from .metadata.llm_extract import extract_metadata
from .metadata.models import VerifiedMetadata
from .metadata.storage import document_revision, save_metadata, StaleDocumentError
from .parsing.cleaning import clean_text
from .parsing.pymupdf_parser import parse_pdf


def ingest_cv(
    cv_path: str, *, document_id: int, client=None, model: str | None = None,
    as_of: date | None = None,
) -> VerifiedMetadata:
    """Extract candidate metadata for an existing document row."""
    from .db import get_connection

    with get_connection() as conn:
        revision = document_revision(conn, document_id)
    pdf = Path(cv_path).read_bytes()
    source_hash = sha256(pdf).hexdigest()
    if revision.content_hash is not None and revision.content_hash != source_hash:
        raise StaleDocumentError("PDF bytes do not match the current document revision")
    parsed = parse_pdf(pdf)
    canonical = clean_text(parsed["text"])
    result = extract_metadata(
        canonical, client=client, model=model, parser=parsed["parser"], as_of=as_of,
    )
    with get_connection() as conn:
        return save_metadata(conn, document_id, revision, source_hash, parsed, canonical, result)
