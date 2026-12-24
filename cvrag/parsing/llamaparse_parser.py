import time

import pymupdf
from llama_cloud import LlamaCloud

from .. import config
from . import PAGE_BREAK
from .validation import validate_parse_result

# Parsing tier: fast | cost_effective | agentic | agentic_plus
# Higher tiers understand complex layouts better, but cost more credits per page.
TIER = "cost_effective"


def parse_pdf(pdf_bytes: bytes, file_name: str = "cv.pdf") -> dict:
    """Extract Markdown text from a PDF using LlamaParse (cloud service)."""
    if not config.LLAMA_CLOUD_API_KEY:
        raise RuntimeError("Missing LLAMA_CLOUD_API_KEY in .env")

    start = time.perf_counter()

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        page_count = doc.page_count

    client = LlamaCloud(api_key=config.LLAMA_CLOUD_API_KEY)
    result = client.parsing.parse(
        tier=TIER,
        version="latest",
        upload_file=(file_name, pdf_bytes, "application/pdf"),
        expand=["markdown"],
    )

    pages = getattr(getattr(result, "markdown", None), "pages", None)
    if not isinstance(pages, list) or len(pages) != page_count:
        raise ValueError("Missing or incomplete LlamaParse Markdown pages")
    texts = []
    for number, page in enumerate(pages, start=1):
        markdown = getattr(page, "markdown", None)
        if (
            getattr(page, "success", None) is not True
            or getattr(page, "page_number", None) != number
            or not isinstance(markdown, str)
        ):
            raise ValueError(f"Invalid LlamaParse response for page {number}")
        texts.append(markdown)

    result_dict = {
        "parser": "llamaparse",
        "text": PAGE_BREAK.join(texts),
        "page_count": page_count,
        "parse_seconds": time.perf_counter() - start,
    }
    return validate_parse_result(result_dict)
