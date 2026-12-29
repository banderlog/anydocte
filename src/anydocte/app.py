"""Bounded raw uploads and two projections of a shared extraction result."""

import asyncio
import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from . import __version__, worker
from .config import Settings
from .result import PageLimitExceeded, Result

logger = logging.getLogger("extractor-proxy")
RAW = {
    "requestBody": {
        "required": True,
        "content": {
            "application/octet-stream": {
                "schema": {"type": "string", "format": "binary"}
            }
        },
    }
}


def metadata(result: Result) -> dict[str, Any]:
    return {
        "provider_version": __version__,
        "mime": result.mime,
        "method": result.method,
        "ocr": result.ocr,
    }


def structured(result: Result) -> dict[str, Any]:
    return {
        "schema_version": 1,
        **metadata(result),
        "outcome": result.outcome,
        "text": result.text.strip(),
        "page_count": result.page_count,
        "pages": None
        if result.pages is None
        else [
            {"page": i, "text": text, "ocr": result.ocr, "method": result.method}
            for i, text in enumerate(result.pages)
        ],
    }


def documents(result: Result) -> list[dict[str, Any]]:
    if result.outcome == "unsupported":
        raise HTTPException(415, "Unsupported document type.")
    if result.outcome == "empty":
        raise HTTPException(422, "No readable text.")
    meta = metadata(result)
    if result.page_count is not None:
        meta["page_count"] = result.page_count
    if result.pages is None:
        return [{"page_content": result.text.strip(), "metadata": meta}]
    return [
        {"page_content": text.strip(), "metadata": {**meta, "page": i}}
        for i, text in enumerate(result.pages)
        if text.strip()
    ]


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="AnyDocTE", version=__version__)
    app.state.settings = settings
    slots = asyncio.Semaphore(settings.max_workers)

    @app.get("/health")
    async def health_check() -> dict[str, Any]:
        return {
            "status": "healthy",
            "max_workers": settings.max_workers,
            "tesseract_custom_config": settings.tesseract_config,
            "pdf_dpi": settings.pdf_dpi,
        }

    async def ingest(request: Request) -> Result:
        length = request.headers.get("content-length")
        if length is not None and int(length) > settings.max_bytes:
            raise HTTPException(413, "Upload exceeds byte limit.")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > settings.max_bytes:
                raise HTTPException(413, "Upload exceeds byte limit.")
            body.extend(chunk)
        if not body:
            raise HTTPException(400, "Empty request payload received.")
        return await worker.run(bytes(body), settings)

    async def process(request: Request) -> Result:
        # No await between checking capacity and immediate acquire.
        if slots.locked():
            raise HTTPException(503, "Extractor busy.", headers={"Retry-After": "1"})
        async with slots:
            try:
                result = await asyncio.wait_for(
                    ingest(request), settings.timeout_seconds
                )
            except HTTPException:
                raise
            except PageLimitExceeded:
                raise HTTPException(413, "PDF exceeds page limit.") from None
            except asyncio.TimeoutError:
                raise HTTPException(504, "Extraction deadline exceeded.") from None
            except Exception:
                logger.error("Extraction failed")
                raise HTTPException(500, "Extraction failed.") from None
            logger.info(
                "Extraction outcome=%s method=%s", result.outcome, result.method
            )
            return result

    @app.put("/v1/process", openapi_extra=RAW)
    async def open_webui(request: Request) -> list[dict[str, Any]]:
        return documents(await process(request))

    @app.post("/v1/extract", openapi_extra=RAW)
    async def extract(request: Request) -> dict[str, Any]:
        return structured(await process(request))

    return app
