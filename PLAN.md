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
