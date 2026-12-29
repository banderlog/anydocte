import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from anydocte import __version__, worker
from anydocte.app import create_app
from anydocte.config import Settings
from anydocte.result import PageLimitExceeded, Result


@pytest.fixture()
def client(monkeypatch):
    async def fake(data, settings):
        return Result("text/plain", "native_text", data.decode())

    monkeypatch.setattr(worker, "run", fake)
    with TestClient(
        create_app(Settings(1, "-l eng", 150, max_bytes=10, timeout_seconds=1))
    ) as c:
        yield c


def test_health(client):
    assert client.get("/health").json() == {
        "status": "healthy",
        "max_workers": 1,
        "tesseract_custom_config": "-l eng",
        "pdf_dpi": 150,
    }


@pytest.mark.parametrize(
    "method,path,status",
    [
        ("POST", "/", 404),
        ("PUT", "/process", 404),
        ("POST", "/process", 404),
        ("POST", "/v1/process", 405),
        ("PUT", "/v1/extract", 405),
    ],
)
def test_no_aliases(client, method, path, status):
    assert client.request(method, path, content=b"test").status_code == status


def test_raw(client, caplog):
    headers = {"X-Filename": "private.txt", "Authorization": "Bearer secret-value"}
    meta = {
        "mime": "text/plain",
        "method": "native_text",
        "ocr": False,
        "provider_version": __version__,
    }
    with caplog.at_level("INFO", logger="extractor-proxy"):
        assert client.put(
            "/v1/process", content=b" hello ", headers=headers
        ).json() == [{"page_content": "hello", "metadata": meta}]
        assert client.post(
            "/v1/extract", content=b" hello ", headers=headers
        ).json() == {
            **meta,
            "text": "hello",
            "outcome": "extracted",
            "page_count": None,
            "pages": None,
            "schema_version": 1,
        }
    assert not any(
        value in caplog.text for value in ("private.txt", "secret-value", "hello")
    )


def test_page_positions(client, monkeypatch):
    async def scan(data, settings):
        return Result("application/pdf", "pdf_ocr", "a\n\nb", 3, ["a", "", "b"])

    monkeypatch.setattr(worker, "run", scan)
    docs = client.put("/v1/process", content=b"x").json()
    assert [(d["page_content"], d["metadata"]["page"]) for d in docs] == [
        ("a", 0),
        ("b", 2),
    ]
    result = client.post("/v1/extract", content=b"x").json()
    assert result["page_count"] == 3 and result["ocr"]
    assert result["pages"][1] == {
        "text": "",
        "page": 1,
        "ocr": True,
        "method": "pdf_ocr",
    }


@pytest.mark.parametrize(
    "method,outcome,status",
    [("unsupported", "unsupported", 415), ("native_text", "empty", 422)],
)
def test_no_text(client, monkeypatch, method, outcome, status):
    async def blank(data, settings):
        return Result("application/octet-stream", method, "")

    monkeypatch.setattr(worker, "run", blank)
    assert client.put("/v1/process", content=b"x").status_code == status
    assert client.post("/v1/extract", content=b"x").json()["outcome"] == outcome


def test_limits(client):
    assert client.put("/v1/process", content=b"").status_code == 400
    assert client.post("/v1/extract", content=b"x" * 11).status_code == 413
    assert (
        client.put("/v1/process", content=iter([b"x" * 6, b"x" * 5])).status_code == 413
    )
    assert client.post("/v1/extract", content=b"x" * 10).status_code == 200


@pytest.mark.parametrize(
    "error,status", [(RuntimeError("sensitive"), 500), (PageLimitExceeded(), 413)]
)
def test_safe_errors(client, monkeypatch, caplog, error, status):
    async def fail(data, settings):
        raise error

    monkeypatch.setattr(worker, "run", fail)
    r = client.post("/v1/extract", content=b"x")
    assert r.status_code == status
    assert "sensitive" not in r.text + caplog.text


def test_busy_timeout_recovery(client, monkeypatch):
    started = threading.Event()

    async def slow(data, settings):
        if not started.is_set():
            started.set()
            await asyncio.sleep(10)
        return Result("text/plain", "native_text", "ok")

    monkeypatch.setattr(worker, "run", slow)
    with ThreadPoolExecutor(1) as pool:
        request = pool.submit(client.post, "/v1/extract", content=b"x")
        assert started.wait(2)
        busy = client.put("/v1/process", content=b"x")
        assert busy.status_code == 503 and busy.headers["retry-after"] == "1"
        assert request.result(timeout=3).status_code == 504
    assert client.put("/v1/process", content=b"x").status_code == 200


def test_real_worker_timeout_cleans_job_directory(monkeypatch):
    """Run a sleeping child instead of OCR; check the OS worker really exits."""
    import os
    import sys
    from pathlib import Path

    spawn = asyncio.create_subprocess_exec
    jobs = []

    async def substitute(*args, **kwargs):
        code = "import pathlib,os,time; pathlib.Path(os.environ['TMPDIR'],'scratch').touch(); time.sleep(30)"
        proc = await spawn(sys.executable, "-c", code, **kwargs)
        jobs.append((proc, Path(kwargs["env"]["TMPDIR"])))
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", substitute)
    with TestClient(
        create_app(Settings(1, "-l eng", 150, timeout_seconds=1))
    ) as client:
        assert client.post("/v1/extract", content=b"x").status_code == 504
        proc, directory = jobs[0]
        assert proc.returncode is not None and proc.returncode < 0
        assert not directory.exists()
        with pytest.raises(ProcessLookupError):
            os.killpg(proc.pid, 0)
