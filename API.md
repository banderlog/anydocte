# AnyDocTE HTTP API v1

Send one file per request as **raw bytes**, not multipart, JSON, a URL or a
storage reference. `Content-Type: application/octet-stream` works for every
file. The service uses libmagic on the bytes, not `Content-Type` or `X-Filename`.
All responses are JSON. This is a private POSIX service, **not an authenticated
endpoint**. Use an isolated network or an authenticating reverse proxy; avoid
forwarding credentials, identity headers or sensitive filenames. AnyDocTE does
not require, validate or log an API key. Do not put private data in URLs.

## Upgrade from 0.x

There are no extraction aliases: `POST /`, `POST /process` and `PUT /process`
return 404. Upgrade callers together or pin the previous release. Use the new
base URL below for Open WebUI. Other clients should migrate to `POST /v1/extract`
and read `outcome` and `text` instead of `page_content`. `GET /health` is unchanged.
Do not assume an unpinned image contains these changes.

## Open WebUI — `PUT /v1/process`

In Admin → Settings → Documents choose **External**. Set Document Loader URL
to **`http://anydocte:5005/v1`** (replace the host with a name reachable from
the WebUI backend). Do **not** include `/process`: the loader appends it.
Open WebUI v0.14.3 requires a nonempty key to select this engine. Use a dummy
value on an isolated test network or the key for your authenticating proxy.

```sh
curl -i -X PUT http://127.0.0.1:5005/v1/process \
  -H 'Content-Type: application/octet-stream' --data-binary @scan.pdf
```

HTTP 200 is always a **nonempty array**. Example for a scanned PDF with a
blank first page (version strings in examples are illustrative):

```json
[
  {"page_content":"Orchard survey","metadata":{
    "provider_version":"1.x.y","mime":"application/pdf","method":"pdf_ocr",
    "ocr":true,"page_count":2,"page":1
  }}
]
```

Metadata contains only scalar values. `page` is **zero-based**. Blank pages
are omitted without renumbering. Without verified boundaries, one document is
returned without `page`; `page_count` is omitted when unknown. Do not infer
page boundaries from Markdown. Unsupported and entirely blank files are errors
on this endpoint so that clients do not index empty text.

## Structured clients (including Beth) — `POST /v1/extract`

```sh
curl -i http://127.0.0.1:5005/v1/extract \
  -H 'Content-Type: application/octet-stream' --data-binary @scan.pdf
```

HTTP 200 describes the extraction outcome, **not** whether indexing succeeded:

```json
{
  "schema_version":1,"provider_version":"1.x.y","mime":"application/pdf",
  "outcome":"extracted","method":"pdf_ocr","ocr":true,
  "text":"Orchard survey","page_count":2,
  "pages":[
    {"page":0,"text":"","method":"pdf_ocr","ocr":true},
    {"page":1,"text":"Orchard survey","method":"pdf_ocr","ocr":true}
  ]
}
```

- `schema_version` is the integer contract version. `provider_version` is the
  installed package version. `mime` is the sniffed MIME type, which can be
  wrong for ambiguous content. `ocr` means Tesseract actually ran.
- `outcome`: `extracted` (nonempty trimmed `text`), `empty` (supported, no
  readable text), or `unsupported` (no extractor). The latter two return `text: ""`.
- `page_count`: verified PDF page count or `null` (unknown/not applicable).
  `pages` is an ordered array of **all** OCR PDF pages including blanks, or
  `null` without verified splits. Page indices start at zero. Nonempty page
  texts are joined with two newlines in `text`. Choose either representation
  for indexing, not both.

| `method` | Extraction | `ocr` |
|---|---|---|
| `native_text` | UTF-8 text, invalid bytes replaced | false |
| `anydoc` | Office, OpenDocument, RTF, EPUB or CSV to Markdown | false |
| `csv_fallback` | CSV parser failed; decoded as text | false |
| `native_pdf` | Inspector document Markdown; no page splits | false |
| `pdf_ocr` | All pages, including mixed PDFs and inspector fallback | true |
| `image_ocr` | Image OCR, no PDF page information | true |
| `unsupported` | No supported handler, including legacy XLS | false |

### How `native_text` is selected

Explicit formats (including PDF, Office, RTF, images and CSV) take precedence.
Remaining `text/*` input is decoded as UTF-8 with replacement as before. For
other eligible MIME types, libmagic must report `us-ascii` or `utf-8` and the
entire payload must be valid UTF-8 without binary control characters. The
fallback excludes opaque binary streams, ZIP, legacy XLS/OLE, PostScript,
fonts and media other than SVG. It does not guess legacy character sets.

Both routes return JSON, JSON Lines, XML and SVG **as source text** when
recognized, not as rendered documents. Treat the output as untrusted text,
not markup. `mime` always retains the original libmagic classification, even
when it is surprising (e.g. indented UTF-8 text detected as `application/x-dtsz`).

## Health and failures

`GET /health` reports liveness and configuration, not available slots or an
OCR self-test. Example:

```json
{"status":"healthy","max_workers":3,"tesseract_custom_config":"-l eng","pdf_dpi":300}
```

Errors use `{"detail":"..."}`. Branch on status, not exception text.

| HTTP | Meaning |
|---|---|
| 400 | Zero-byte body |
| 413 | Upload byte or PDF page limit exceeded |
| 415 | Unsupported input (Open WebUI only) |
| 422 | No readable text (Open WebUI only) |
| 500 | Pipeline failed, including unverifiable PDF page count or incomplete rendering |
| 503 | All slots occupied; `Retry-After: 1` (seconds), use bounded backoff |
| 504 | Upload/extraction deadline exceeded; avoid blindly replaying expensive files |

## Resource controls

CLI flags override startup environment values. All numeric limits must be positive.

| Environment | CLI | Default |
|---|---|---|
| `MAX_WORKERS` | `--max-workers` | CPU count (fallback 4; Nix images set 4) |
| `MAX_BYTES` | `--max-bytes` | 33554432 (32 MiB) |
| `MAX_PAGES` | `--max-pages` | 500 PDF pages |
| `TIMEOUT_SECONDS` | `--timeout-seconds` | 120 |
| `PDF_DPI` | `--pdf-dpi` | 200 |
| `TESSERACT_CUSTOM_CONFIG` | `--tesseract-config` | `-l eng+ukr+rus --oem 1 --psm 3` |

Slots are shared by both routes within one server process, acquired before
reading the body. Extra requests are rejected, not queued. The deadline covers
upload and extraction, not sending the response. Each job starts a separate
worker; on timeout its process group is killed. PDF pages are rendered in
batches of four. Byte and page limits **do not bound** decompressed image
size, archive expansion or response memory. Set container CPU, memory and
temporary storage limits and configure upstream timeouts accordingly.
