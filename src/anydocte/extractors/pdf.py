"""Smart PDF handling: native extraction via pdf-inspector, OCR fallback."""

import logging
from typing import List, Optional

import pdf_inspector
from pdf2image import convert_from_bytes, pdfinfo_from_bytes
import pytesseract

from ..config import Settings
from ..result import PageLimitExceeded, Result

logger = logging.getLogger("extractor-proxy")

# Pages are rendered in batches instead of all at once: at the default 200 DPI
# an A4 page costs ~12 MB as RGB, so a few hundred pages rendered eagerly would
# exhaust RAM (and MAX_WORKERS multiplies it). Batching bounds peak memory to
# this many pages regardless of document length; output is unchanged.
OCR_PAGE_BATCH = 4


def _page_count(pdf_bytes: bytes) -> Optional[int]:
    """Page count without rendering; None if poppler cannot report it."""
    try:
        pages = pdfinfo_from_bytes(pdf_bytes).get("Pages")
        return int(pages) if pages is not None else None
    except Exception:
        return None


def _full_pdf_ocr(pdf_bytes: bytes, settings: Settings, total: int) -> Result:
    extracted_pages: List[str] = []
    first = 1
    while first <= total:
        last = min(first + OCR_PAGE_BATCH - 1, total)
        pages = convert_from_bytes(
            pdf_bytes, fmt="png", dpi=settings.pdf_dpi, first_page=first, last_page=last
        )
        remaining = iter(pages)
        try:
            if len(pages) != last - first + 1:
                raise ValueError("Incomplete PDF render")
            for page in remaining:
                try:
                    extracted_pages.append(
                        pytesseract.image_to_string(
                            page, config=settings.tesseract_config
                        ).strip()
                    )
                finally:
                    page.close()
        finally:
            # On failure also release the rest of this rendered batch.
            for page in remaining:
                page.close()
        first = last + 1

    text = "\n\n".join(filter(None, extracted_pages))
    return Result("application/pdf", "pdf_ocr", text, total, extracted_pages)


def extract(pdf_bytes: bytes, settings: Settings) -> Result:
    total = _page_count(pdf_bytes)
    if total is None or total < 1:
        raise ValueError("Cannot verify PDF page count")
    if total > settings.max_pages:
        raise PageLimitExceeded
    try:
        result = pdf_inspector.process_pdf_bytes(pdf_bytes)
        markdown = getattr(result, "markdown", None)
        if (
            getattr(result, "pdf_type", "").lower() == "text_based"
            and isinstance(markdown, str)
            and len(markdown.strip()) > 20
        ):
            # Inspector gives document Markdown, not verified page boundaries.
            return Result("application/pdf", "native_pdf", markdown.strip(), total)
    except Exception:
        logger.warning("PDF inspection failed; falling back to OCR")
    return _full_pdf_ocr(pdf_bytes, settings, total)
