import os

import pytest

import anydocte.cli as cli
from anydocte.config import Settings


def test_defaults_come_from_env(monkeypatch):
    monkeypatch.setenv("HOST", "127.0.0.1")
    monkeypatch.setenv("PORT", "6000")
    monkeypatch.setenv("MAX_WORKERS", "7")
    monkeypatch.setenv("TESSERACT_CUSTOM_CONFIG", "-l ukr")
    monkeypatch.setenv("PDF_DPI", "250")
    args = cli.build_arg_parser(Settings.from_env()).parse_args([])
    assert (args.host, args.port) == ("127.0.0.1", 6000)
    assert cli.settings_from_args(args) == Settings(
        max_workers=7, tesseract_config="-l ukr", pdf_dpi=250
    )


def test_bare_defaults(monkeypatch):
    for var in ("HOST", "PORT", "MAX_WORKERS", "TESSERACT_CUSTOM_CONFIG", "PDF_DPI"):
        monkeypatch.delenv(var, raising=False)
    args = cli.build_arg_parser(Settings.from_env()).parse_args([])
    assert (args.host, args.port) == ("0.0.0.0", 5005)
    assert cli.settings_from_args(args) == Settings(
        max_workers=os.cpu_count() or 4,
        tesseract_config="-l eng+ukr+rus --oem 1 --psm 3",
        pdf_dpi=200,
    )


def test_cli_overrides_env(monkeypatch):
    monkeypatch.setenv("MAX_WORKERS", "7")
    monkeypatch.setenv("TESSERACT_CUSTOM_CONFIG", "-l ukr")
    monkeypatch.setenv("PDF_DPI", "250")
    parser = cli.build_arg_parser(Settings.from_env())
    args = parser.parse_args(
        ["--max-workers", "2", "--tesseract-config", "-l eng", "--pdf-dpi", "100"]
    )
    assert cli.settings_from_args(args) == Settings(
        max_workers=2, tesseract_config="-l eng", pdf_dpi=100
    )


def test_main_wiring(monkeypatch):
    calls = {}

    def fake_uvicorn_run(app, **kwargs):
        calls["app"] = app
        calls.update(kwargs)

    monkeypatch.setattr(cli.uvicorn, "run", fake_uvicorn_run)
    monkeypatch.setenv("MAX_WORKERS", "3")
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.setattr("sys.argv", ["anydocte", "--port", "7777"])

    cli.main()

    assert calls["host"] == "0.0.0.0"
    assert calls["port"] == 7777
    assert calls["reload"] is False
    assert calls["app"].state.settings.max_workers == 3


@pytest.mark.parametrize(
    ("var", "value", "expected"),
    [
        ("PORT", "abc", "invalid PORT='abc'"),
        ("MAX_WORKERS", "abc", "invalid MAX_WORKERS='abc'"),
        ("MAX_WORKERS", "-1", "max_workers must be >= 1"),
        ("PDF_DPI", "0", "pdf_dpi must be >= 1"),
    ],
)
def test_bad_config_exits_with_a_readable_message(monkeypatch, var, value, expected):
    """Misconfiguration must not dump a traceback (a bad PORT even broke --help)."""
    for name in ("HOST", "PORT", "MAX_WORKERS", "PDF_DPI"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(var, value)
    monkeypatch.setattr("sys.argv", ["anydocte"])

    with pytest.raises(SystemExit) as excinfo:
        cli.main()

    assert expected in str(excinfo.value)


def test_limits(monkeypatch):
    monkeypatch.setenv("MAX_BYTES", "512")
    monkeypatch.setenv("MAX_PAGES", "10")
    monkeypatch.setenv("TIMEOUT_SECONDS", "30")
    settings = Settings.from_env()
    assert (settings.max_bytes, settings.max_pages, settings.timeout_seconds) == (
        512,
        10,
        30,
    )
    parser = cli.build_arg_parser(settings)
    parsed = cli.settings_from_args(
        parser.parse_args(
            ["--max-bytes", "256", "--max-pages", "8", "--timeout-seconds", "20"]
        )
    )
    assert (parsed.max_bytes, parsed.max_pages, parsed.timeout_seconds) == (256, 8, 20)
    for name in ("MAX_BYTES", "MAX_PAGES", "TIMEOUT_SECONDS"):
        with monkeypatch.context() as m:
            m.setenv(name, "0")
            with pytest.raises(ValueError, match=name.lower()):
                Settings.from_env()
