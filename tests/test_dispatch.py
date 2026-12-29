"""Dispatch routing tests.

Per CONSTITUTION.md rule 5 these must not touch the real OCR stack: the
concrete extractors are monkeypatched, and the libmagic sniff is stubbed so
the routing table can be exercised without crafting real fixture files.
"""

import io

import anydoc
import pytest

import anydocte.extractors as extractors
from anydocte.config import Settings
from anydocte.extractors import image, pdf
from anydocte.result import Result

SETTINGS = Settings(max_workers=1, tesseract_config="-l eng", pdf_dpi=150)

IMAGE_MIMES = [
    "image/png",
    "image/jpeg",
    "image/tiff",
    "image/bmp",
    "image/webp",
]

ANYDOC_MIMES = [
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/msword",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.oasis.opendocument.presentation",
    "application/rtf",
    "application/epub+zip",
]


@pytest.fixture()
def sniff(monkeypatch):
    """Force the libmagic sniff to report a chosen MIME type."""

    def _set(mime: str) -> None:
        monkeypatch.setattr(
            extractors.magic, "from_buffer", lambda data, mime=True, _m=mime: _m
        )

    return _set


@pytest.mark.parametrize("mime", IMAGE_MIMES)
def test_image_mimes_route_to_ocr(mime, sniff, monkeypatch):
    sniff(mime)
    monkeypatch.setattr(image, "extract", lambda data, s: "<img>")
    result = extractors.extract(b"x", SETTINGS)
    assert (result.text, result.method) == ("<img>", "image_ocr")


def test_pdf_routes_to_pdf_extractor(sniff, monkeypatch):
    sniff("application/pdf")
    monkeypatch.setattr(
        pdf, "extract", lambda data, s: Result("application/pdf", "pdf_ocr", "<pdf>")
    )
    result = extractors.extract(b"x", SETTINGS)
    assert (result.text, result.method) == ("<pdf>", "pdf_ocr")


@pytest.mark.parametrize("mime", ANYDOC_MIMES)
def test_anydoc_mimes_route_to_anydoc(mime, sniff, monkeypatch):
    sniff(mime)
    monkeypatch.setattr(anydoc, "to_markdown_bytes", lambda data, *a, **kw: "<office>")
    result = extractors.extract(b"x", SETTINGS)
    assert (result.text, result.method) == ("<office>", "anydoc")


def test_csv_passes_explicit_format_to_anydoc(sniff, monkeypatch):
    """anydoc cannot sniff a bare CSV, so the format must be passed through."""
    sniff("text/csv")
    seen = {}

    def fake(data, fmt=None, **kw):
        seen["fmt"] = fmt
        return "<csv>"

    monkeypatch.setattr(anydoc, "to_markdown_bytes", fake)
    result = extractors.extract(b"a,b\n1,2\n", SETTINGS)
    assert (result.text, result.method) == ("<csv>", "anydoc")
    assert seen["fmt"] == "csv"


def test_corrupt_csv_falls_back_to_plain_text(sniff, monkeypatch):
    """A CSV anydoc cannot parse is still ingested, as plain text."""
    sniff("text/csv")

    def boom(data, fmt=None, **kw):
        raise ValueError("record 2: wrong number of fields")

    monkeypatch.setattr(anydoc, "to_markdown_bytes", boom)
    result = extractors.extract(b"a,b,c\n1,2\n", SETTINGS)
    content, method = result.text, result.method
    assert method == "csv_fallback"
    assert content == "a,b,c\n1,2\n"


def test_corrupt_csv_fallback_survives_bad_utf8(sniff, monkeypatch):
    """The fallback must not trade a CSV error for a decode error."""
    sniff("text/csv")

    def boom(data, fmt=None, **kw):
        raise ValueError("parse error")

    monkeypatch.setattr(anydoc, "to_markdown_bytes", boom)
    result = extractors.extract(b"a,b\n1,\xff\xfe\n", SETTINGS)
    content, method = result.text, result.method
    assert method == "csv_fallback"
    assert "a,b" in content


def test_csv_fallback_is_logged(sniff, monkeypatch, caplog):
    sniff("text/csv")

    def boom(data, fmt=None, **kw):
        raise ValueError("ragged rows")

    monkeypatch.setattr(anydoc, "to_markdown_bytes", boom)
    with caplog.at_level("WARNING", logger="extractor-proxy"):
        extractors.extract(b"a,b\n1\n", SETTINGS)
    assert "CSV parse failed" in caplog.text
    assert "ragged rows" not in caplog.text


def test_healthy_csv_does_not_use_fallback(sniff, monkeypatch):
    """The happy path must stay on anydoc, not silently degrade."""
    sniff("text/csv")
    monkeypatch.setattr(anydoc, "to_markdown_bytes", lambda data, *a, **kw: "| a |")
    result = extractors.extract(b"a\n1\n", SETTINGS)
    assert (result.text, result.method) == ("| a |", "anydoc")


def test_non_csv_anydoc_failure_still_propagates(sniff, monkeypatch):
    """The fallback is CSV-only: a broken docx must still surface as a 500."""
    sniff("application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    def boom(data, fmt=None, **kw):
        raise ValueError("corrupt zip")

    monkeypatch.setattr(anydoc, "to_markdown_bytes", boom)
    with pytest.raises(ValueError, match="corrupt zip"):
        extractors.extract(b"PK\x03\x04junk", SETTINGS)


def test_plain_text_is_decoded_natively(sniff):
    sniff("text/plain")
    result = extractors.extract(b"hello world", SETTINGS)
    assert (result.text, result.method) == ("hello world", "native_text")


def test_single_column_csv_is_sniffed_as_plain_text(sniff, monkeypatch):
    """libmagic needs a delimiter to say `text/csv`.

    A one-column file is reported `text/plain`, so it takes the native_text
    path rather than anydoc. Content is preserved, just not tabulated. Pinned
    so the behaviour is not mistaken for a regression.
    """
    sniff("text/plain")

    def unexpected(data, fmt=None, **kw):
        raise AssertionError("single-column CSV must not reach anydoc")

    monkeypatch.setattr(anydoc, "to_markdown_bytes", unexpected)
    result = extractors.extract(b"name\nbolt\nnut\n", SETTINGS)
    assert (result.text, result.method) == (
        "name\nbolt\nnut\n",
        "native_text",
    )


def test_text_subtype_without_extension_falls_back_to_native_text(sniff):
    """text/* with no mimetypes extension still decodes instead of failing."""
    sniff("text/x-shellscript")
    result = extractors.extract(b"#!/bin/sh\n", SETTINGS)
    assert (result.text, result.method) == (
        "#!/bin/sh\n",
        "native_text",
    )


def test_invalid_utf8_is_replaced_not_raised(sniff):
    sniff("text/plain")
    result = extractors.extract(b"ok \xff\xfe bad", SETTINGS)
    content, method = result.text, result.method
    assert method == "native_text"
    assert "ok " in content


def test_unknown_binary_is_unsupported(sniff):
    sniff("application/octet-stream")
    result = extractors.extract(b"\x00\x01garbage", SETTINGS)
    assert (result.text, result.method) == (
        "",
        "unsupported",
    )


@pytest.mark.parametrize(
    "mime",
    [
        "application/vnd.ms-excel",  # -> ".xls"
        "application/x-ole-storage",  # generic OLE2, guess_extension -> None
    ],
)
def test_legacy_xls_and_bare_ole2_are_unsupported(mime, sniff):
    """`.xls` must NOT reach anydoc, which has no such format.

    anydoc supports doc/ppt but not xls (`unknown format "xls"`), and
    autodetect on OLE2 bytes raises `UnsupportedError` — so routing these to
    it would turn a clean empty result into an HTTP 500. Pinned so a
    well-meaning "add .xls support" change fails here, not in production.
    Contrast `.doc`/`.ppt`, which anydoc does support and which therefore
    route to it (and correctly propagate a 500 when genuinely malformed).
    """
    sniff(mime)
    result = extractors.extract(b"\xd0\xcf\x11\xe0garbage", SETTINGS)
    content, method = result.text, result.method
    assert method == "unsupported"
    assert content == ""


@pytest.mark.parametrize(
    "mime", ["application/msword", "application/vnd.ms-powerpoint"]
)
def test_legacy_doc_and_ppt_do_reach_anydoc(mime, sniff, monkeypatch):
    """The counterpart: doc/ppt ARE anydoc formats, so they must be routed."""
    sniff(mime)
    monkeypatch.setattr(anydoc, "to_markdown_bytes", lambda data, *a, **kw: "<legacy>")
    result = extractors.extract(b"\xd0\xcf\x11\xe0x", SETTINGS)
    assert (result.text, result.method) == (
        "<legacy>",
        "anydoc",
    )


def test_anydoc_receives_no_explicit_format_for_office(sniff, monkeypatch):
    """Office types rely on anydoc's own sniffing; only CSV names a format.

    Asserts the real call shape rather than swallowing any args, so a
    signature regression cannot hide behind a permissive fake.
    """
    sniff("application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    seen = {}

    def fake(data, fmt=None, **kw):
        seen["data"] = data
        seen["fmt"] = fmt
        seen["kw"] = kw
        return "<office>"

    monkeypatch.setattr(anydoc, "to_markdown_bytes", fake)
    result = extractors.extract(b"PK\x03\x04", SETTINGS)
    assert (result.text, result.method) == ("<office>", "anydoc")
    assert seen["fmt"] is None, "office paths must not pass an explicit format"
    assert seen["kw"] == {}
    assert seen["data"] == b"PK\x03\x04"


def test_settings_passed_through(sniff, monkeypatch):
    sniff("image/png")
    captured = {}

    def fake(data, s):
        captured["s"] = s
        return "ok"

    monkeypatch.setattr(image, "extract", fake)
    result = extractors.extract(b"x", SETTINGS)
    assert (result.text, result.method) == ("ok", "image_ocr")
    assert captured["s"] is SETTINGS


def test_real_png_bytes_route_by_content(monkeypatch):
    """Routing is content-based: real PNG bytes need no filename hint.

    This uses the real libmagic sniff (cheap, no OCR) but stubs the extractor,
    so it stays within the no-OCR tier of CONSTITUTION.md rule 5.
    """
    from PIL import Image as PILImage

    monkeypatch.setattr(image, "extract", lambda data, s: "<img>")
    buf = io.BytesIO()
    PILImage.new("L", (8, 8), 255).save(buf, format="PNG")
    result = extractors.extract(buf.getvalue(), SETTINGS)
    assert (result.text, result.method) == ("<img>", "image_ocr")


@pytest.mark.parametrize(
    "data",
    [
        "  Вишневий сад\n".encode(),
        b'{"station":"Orchard"}',
        b'{"key":1}\n{"key":2}\n',
        b'<?xml version="1.0"?><item>Orchard</item>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><text>Orchard</text></svg>',
    ],
)
def test_real_magic_text_outside_text_mime(data):
    mime = extractors.magic.from_buffer(data, mime=True)
    result = extractors.extract(data, SETTINGS)
    assert result == Result(mime, "native_text", data.decode())


@pytest.mark.parametrize(
    "mime",
    [
        "application/postscript",
        "application/vnd.ms-excel",
        "application/x-ole-storage",
        "application/zip",
        "application/octet-stream",
        "image/x-portable-bitmap",
        "audio/mpeg",
        "video/mp4",
        "font/woff",
    ],
)
def test_non_document_formats_reject_ascii_source(mime, sniff):
    sniff(mime)
    assert extractors.extract(b"plain ASCII source", SETTINGS).outcome == "unsupported"


@pytest.mark.parametrize("suffix", [b"\x00", b"\xff", b"\x01"])
def test_fallback_checks_beyond_magic_prefix(sniff, suffix):
    sniff("application/json")
    data = b"abc " * 400000 + suffix
    assert extractors.extract(data, SETTINGS).outcome == "unsupported"


def test_unknown_mime_uses_encoding_not_mime_alone(sniff, monkeypatch):
    from unittest.mock import Mock

    sniff("application/x-unusual")
    probe = Mock()
    monkeypatch.setattr(extractors.magic, "Magic", probe)
    probe.return_value.from_buffer.return_value = "binary"
    assert extractors.extract(b"plain ASCII", SETTINGS).outcome == "unsupported"
    probe.return_value.from_buffer.return_value = "us-ascii"
    assert extractors.extract(b"plain ASCII", SETTINGS).method == "native_text"
    probe.assert_called_with(mime_encoding=True)
