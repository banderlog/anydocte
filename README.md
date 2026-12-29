# Anydocte

Private raw-byte document extraction for Open WebUI and structured API clients.
See **[HTTP API v1 and migration guide](API.md)** for examples, metadata,
page numbering, error handling and resource limits. 

| Method | Path          | Result                                           |
| ---    | ---           | ---                                              |
| GET    | `/health`     | Liveness and configuration                       |
| PUT    | `/v1/process` | Open WebUI documents with metadata               |
| POST   | `/v1/extract` | Structured result with outcome and page evidence |

File types are detected from the **content** with libmagic, not from the
filename, so a mislabeled upload still takes the right path:

| Detected type                               | Handling                                                    |
| ---                                         | ---                                                         |
| png/jpg/jpeg/tiff/bmp/webp                  | Tesseract OCR                                               |
| pdf                                         | pdf_inspector; full OCR for scanned/mixed PDFs              |
| csv                                         | anydoc → markdown (falls back to plain text if unparseable) |
| doc/docx/odt/ppt/pptx/rtf/epub/xlsx/ods/odp | anydoc → markdown                                           |
| any other `text/*`                          | decoded as UTF-8 directly                                   |
| Other verified ASCII/UTF-8 (e.g. JSON, JSONL, SVG) | original source text, not rendered or parsed |
| anything else                               | reported as unsupported                                     |

> [!note]
> legacy **`.xls`** (Excel 97–2003) is *not* supported — anydoc has no `xls`
> format — so those uploads return `unsupported` or HTTP 415.
> Convert them to `.xlsx` first.


## Dependencies

- System (POSIX; worker cancellation uses process groups):
    - tesseract-ocr
    - poppler-utils
    - libmagic (the `file` package; `python-magic` loads it at runtime)
- Python:
    - `pyproject.toml` (install with `pip install -e .` or `uv pip install -e .`)


## Notes on tesseract

Tesseract languages are heavy, thus I have few versions:
- `docker_slim.nix` with rus+ukr+eng languages
- `docker_full.nix` with all languages
- bare python setup, so one can manage tesseract by himself

---

## Usage

### 1. Run server

#### 1.1 Bare python way

It implies that tesseract, poppler-utils and libmagic already installed

```bash
# install the package with dependencies in a venv
python -m venv venv
./venv/bin/pip install -e .

# if you get "ImportError: failed to find libmagic", point the loader at it,
# e.g. on NixOS:  export LD_LIBRARY_PATH=$(dirname $(readlink -f $(which file)))/../lib

# start with args
./venv/bin/anydocte --tesseract-config "-l eng+rus+ukr --psm 3" --max-workers 8 --port 5005
# (equivalent: ./venv/bin/python -m anydocte ...)

# OR start with envs
MAX_WORKERS=8 \
PORT=5005 \
PDF_DPI=300 \
TESSERACT_CUSTOM_CONFIG='-l eng --psm 6' \
./venv/bin/anydocte
```

#### 1.2 Docker way

Both Nix images ship the installed application, Python dependencies, Poppler,
libmagic and OCR data. They start directly with `python -m anydocte`, without
pip or internet access. Use a private service network for clients. The root
filesystem can be read-only with a writable `/tmp` for worker scratch files.
Building may require network access for missing Nix inputs. See the
[image build, dependency updates and offline verification guide](dockerhub_notes.md).

Build and run locally on Linux x86-64 (use `docker_slim.nix` for eng/ukr/rus):

```bash
nix-build docker_full.nix
docker load < result
# Set VERSION to the version reported by docker load:
docker run --rm --pull=never --read-only --tmpfs /tmp:mode=1777 \
  -p 127.0.0.1:5005:5005 -e PDF_DPI=300 "anydocte:${VERSION}-full"
```

### 2. Configure Open WebUI

1. Admin → Settings → Documents → select **External**.
2. Set **Document Loader URL** to `http://anydocte:5005/v1` using the backend-reachable host, not the full route.
3. Set a nonempty API key. AnyDocTE does **not** authenticate; see [network settings](API.md).
4. Add `image/*` to Supported Media MIME Types if needed.

## Args and Envs

See [resource controls](API.md#resource-controls) for limits, defaults and CLI
overrides. Bind address and port: `HOST` / `--host` (default `0.0.0.0`),
`PORT` / `--port` (default `5005`). Prefer loopback or an isolated service network.
