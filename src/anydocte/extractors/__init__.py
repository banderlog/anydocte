"""Content-based dispatch to the concrete extractors.

The file type is sniffed from the bytes themselves with libmagic, so the
client-supplied filename never influences routing.
"""

import logging
import mimetypes
import re
from typing import Optional

import anydoc
import magic

from ..config import Settings
from ..result import Result
from . import image, pdf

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


# Some structured formats have printable headers or entirely ASCII source.
# Never treat their representation as the document's searchable text.
_NON_TEXT_MIMES = frozenset(
    {
        "application/octet-stream",
        "application/pdf",
        "application/postscript",
        "application/rtf",
        "text/rtf",
        "application/vnd.ms-excel",
        "application/x-ole-storage",
        "application/zip",
    }
)
_BINARY_CONTROLS = re.compile(rb"[\x00-\x08\x0b\x0e-\x1f\x7f]")


def _fallback_text(data: bytes, mime: str) -> Optional[str]:
    """Recognize text even when libmagic assigns a non-text MIME type."""
    if mime in _NON_TEXT_MIMES:
        return None
    if mime != "image/svg+xml" and mime.startswith(
        ("image/", "audio/", "video/", "font/")
    ):
        return None
    encoding = magic.Magic(mime_encoding=True).from_buffer(data)
    if encoding not in ("us-ascii", "utf-8"):
        return None
    # libmagic may classify a prefix. Validate the entire payload without
    # replacement so a binary suffix can't silently enter the text index.
    if _BINARY_CONTROLS.search(data):
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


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

    text = _fallback_text(data, mime_type)
    if text is not None:
        return Result(mime_type, "native_text", text)

    return Result(mime_type, "unsupported", "")
