"""Content-based dispatch to the concrete extractors.

The file type is sniffed from the bytes themselves with libmagic, so the
client-supplied filename never influences routing.
"""

import logging
import mimetypes

import anydoc
import magic

from ..config import Settings
from . import image, pdf
from ..result import Result

logger = logging.getLogger("extractor-proxy")

TESSERACT_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp")
ANYDOC_EXTENSIONS = (
    ".doc",
    ".docx",
    ".odt",
    ".ppt",
    ".pptx",
    ".rtf",
    ".epub",
    ".xlsx",
    ".ods",
    ".odp",
)


def _decode_text(data: bytes) -> str:
    """Best-effort UTF-8 decode; undecodable bytes are replaced, never raised."""
    return data.decode("utf-8", errors="replace")


def extract(data: bytes, settings: Settings) -> Result:
    mime_type = magic.from_buffer(data, mime=True)
    extension = mimetypes.guess_extension(mime_type)

    if extension in TESSERACT_IMAGE_EXTENSIONS:
        return Result(mime_type, "image_ocr", image.extract(data, settings))

    if extension == ".pdf":
        return pdf.extract(data, settings)

    # anydoc cannot sniff a bare CSV, so the format is passed explicitly.
    # A malformed CSV (ragged rows, broken quoting) must still be ingested,
    # so fall back to plain text rather than failing the whole request.
    if extension == ".csv":
        try:
            return Result(mime_type, "anydoc", anydoc.to_markdown_bytes(data, "csv"))
        except Exception:
            logger.warning("CSV parse failed; falling back to plain text")
            return Result(mime_type, "csv_fallback", _decode_text(data))

    if extension in ANYDOC_EXTENSIONS:
        return Result(mime_type, "anydoc", anydoc.to_markdown_bytes(data))

    if mime_type.startswith("text/"):
        return Result(mime_type, "native_text", _decode_text(data))

    return Result(mime_type, "unsupported", "")
