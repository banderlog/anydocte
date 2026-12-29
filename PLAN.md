# Versioned extraction transition

Approved breaking change: retire unversioned extraction (pin the old release
for legacy callers). Keep health stable. No publication or deployment.

1. Return one structured result with the sniffed MIME, actual method, and
   reliable page evidence; keep real PDF batches and blank positions.
2. Bound both routes before upload; supervise a process group per extraction.
   Serialize separately for Open WebUI and structured clients such as Beth.
3. Update the constitution, API reference and migration guide. Verify unit,
   real pipeline, CLI, Nix syntax and external loader checks on loopback.

## Encoding fallback patch

1. Pin the three observed misses and reject binary or structured false positives.
2. After existing format handlers, check libmagic encoding and validate the
   complete payload before returning `native_text`; preserve sniffed MIME.
3. Document the fallback and verify both clients, real OCR, CLI and Nix syntax.

## Offline slim and full images

Use the existing Nix build entry points. Resolve and hash the Linux image
wheels at maintenance time, install inside the build, and run the installed
module directly. No startup downloads or writable application directory.
Exercise both images without networking and with a read-only root, including
real image and PDF OCR through the loopback HTTP API. No push or publication.

### Native Python derivations

Replace the build-time pip target with one buildPythonPackage per locked
wheel and a checked pyproject application. Build the interpreter environment
with withPackages and verify child workers in both offline variants.

### Prefer Nixpkgs and source builds

Supersede the separate wheel lock: use Nixpkgs' Python packages including
Uvicorn standard extras. Build the only missing dependency, pdf-inspector,
from its hashed source and vendored Cargo.lock using Maturin. Verify the
installed version, imports and both offline variants before replacing artifacts.

### Standalone PDF Inspector

Use the verified standalone 1.27.0 derivation for both images via callPackage.
Keep the Python dependency floor unchanged; a Nixpkgs submission is separate.
