"""Fixed windows over canonical cleaned CV text."""

from . import Chunk, _build_chunks, _validate_size


def chunk_fixed_size(
    text: str,
    chunk_size: int = 1000,
    overlap: int = 0,
    *,
    document_id: int | str | None = None,
) -> list[Chunk]:
    """Use character windows with stride chunk_size - overlap.

    The final window may be shorter. Whitespace-only windows are omitted.
    """
    _validate_size(chunk_size, "chunk_size")
    if type(overlap) is not int or not 0 <= overlap < chunk_size:
        raise ValueError("overlap must be an integer in [0, chunk_size)")

    def spans():
        for start in range(0, len(text), chunk_size - overlap):
            end = min(start + chunk_size, len(text))
            yield start, end, None, None
            if end == len(text):
                break

    return _build_chunks(text, spans(), document_id=document_id, strategy="fixed_size")
