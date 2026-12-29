"""Supervise one isolated extraction per slot on POSIX."""

import asyncio
import json
import os
import signal
import sys
from contextlib import suppress
from dataclasses import asdict
from tempfile import TemporaryDirectory

from .config import Settings
from .result import PageLimitExceeded, Result


def main() -> None:
    from .extractors import extract

    settings = Settings(**json.loads(sys.stdin.buffer.readline()))
    try:
        result = extract(sys.stdin.buffer.read(), settings)
    except PageLimitExceeded:
        raise SystemExit(42) from None
    print(json.dumps(asdict(result)))


async def run(data: bytes, settings: Settings) -> Result:
    # Parent owns cleanup even if an OCR subprocess is killed mid-write.
    with TemporaryDirectory(prefix="anydocte-") as tmp:
        return await _run(data, settings, tmp)


async def _run(data: bytes, settings: Settings, tmp: str) -> Result:
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "anydocte.worker",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        start_new_session=True,
        env={**os.environ, "TMPDIR": tmp},
    )
    header = json.dumps(asdict(settings)).encode() + b"\n"
    # Keep draining the pipes on cancellation; otherwise wait() can block on
    # buffered stdout if a large result was in flight when the deadline hit.
    io = asyncio.create_task(proc.communicate(header + data))
    try:
        output, _ = await asyncio.shield(io)
    except asyncio.CancelledError:
        # Cancellation (including wait_for deadlines) must stop Poppler and
        # Tesseract too, before the HTTP handler releases its admission slot.
        with suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        await io
        raise
    if proc.returncode == 42:
        raise PageLimitExceeded
    if proc.returncode:
        raise RuntimeError("Extraction worker failed")
    return Result(**json.loads(output))


if __name__ == "__main__":
    main()
