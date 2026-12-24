"""Persist one extraction snapshot and read only metadata bound to its source."""

from datetime import datetime
from typing import NamedTuple

from psycopg.types.json import Jsonb

from .evidence import text_hash
from .models import VerifiedMetadata


class StaleDocumentError(RuntimeError):
    """The document changed before this extraction could be written."""


class DocumentRevision(NamedTuple):
    file_id: str
    content_hash: str | None
    modified_at: datetime | None


def document_revision(conn, document_id: int, *, lock: bool = False) -> DocumentRevision:
    query = "SELECT drive_file_id, content_hash, drive_modified_at FROM documents WHERE id = %s"
    if lock:
        query += " FOR UPDATE"
    row = conn.execute(query, (document_id,)).fetchone()
    if row is None:
        raise StaleDocumentError("Document does not exist")
    return DocumentRevision(*row)


def save_metadata(
    conn, document_id: int, revision: DocumentRevision, source_hash: str,
    parsed: dict, canonical: str, result: VerifiedMetadata,
) -> VerifiedMetadata:
    """Write metadata and both text representations in the caller's transaction."""
    if result.parser != parsed["parser"] or result.text_hash != text_hash(canonical):
        raise ValueError("Metadata does not match the canonical text")
    if document_revision(conn, document_id, lock=True) != revision or (
        revision.content_hash is not None and revision.content_hash != source_hash
    ):
        raise StaleDocumentError("Document changed during metadata extraction")

    if revision.content_hash is None:
        conn.execute("UPDATE documents SET content_hash = %s WHERE id = %s", (source_hash, document_id))
    conn.execute(
        """
        INSERT INTO parsed_texts (document_id, parser, text, cleaned_text, page_count, parse_seconds)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (document_id, parser) DO UPDATE
        SET text = EXCLUDED.text, cleaned_text = EXCLUDED.cleaned_text,
            page_count = EXCLUDED.page_count, parse_seconds = EXCLUDED.parse_seconds
        """,
        (document_id, result.parser, parsed["text"], canonical, parsed["page_count"], parsed["parse_seconds"]),
    )

    result = result.model_copy(update={"document_id": document_id})
    conn.execute(
        """
        UPDATE documents
        SET metadata = jsonb_set(metadata, '{candidate}', %s), updated_at = now()
        WHERE id = %s
        """,
        (Jsonb(result.model_dump(mode="json")), document_id),
    )
    return result


def load_metadata(conn, document_id: int) -> VerifiedMetadata | None:
    """Read the current extraction status and claims, if bound to valid text."""
    row = conn.execute(
        """
        SELECT d.metadata -> 'candidate', p.cleaned_text
        FROM documents AS d
        JOIN parsed_texts AS p
          ON p.document_id = d.id AND p.parser = (d.metadata #>> '{candidate,parser}')
        WHERE d.id = %s AND p.cleaned_text IS NOT NULL
        """,
        (document_id,),
    ).fetchone()
    if row is None:
        return None
    payload, canonical = row
    if payload.get("document_id") != document_id or payload.get("text_hash") != text_hash(canonical):
        return None
    return VerifiedMetadata.model_validate(payload)
