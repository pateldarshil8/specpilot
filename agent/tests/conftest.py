from __future__ import annotations

import functools
import http.server
import os
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from specpilot.browser import BrowserError, BrowserSession
from specpilot.config import Settings

SITE_DIR = Path(__file__).parent / "fixtures" / "site"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:  # keep test output clean
        pass


@pytest.fixture(scope="session")
def site_url() -> Iterator[str]:
    handler = functools.partial(_Quiet, directory=str(SITE_DIR))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, llm_provider="mock", headless=True, **_browser_overrides())


def _browser_overrides() -> dict[str, str]:
    out: dict[str, str] = {}
    if path := os.environ.get("SPECPILOT_BROWSER_EXECUTABLE_PATH"):
        out["browser_executable_path"] = path
    if args := os.environ.get("SPECPILOT_BROWSER_ARGS"):
        out["browser_args"] = args
    return out


@pytest.fixture
def session(site_url: str, settings: Settings, tmp_path: Path) -> Iterator[BrowserSession]:
    sess = BrowserSession(settings, site_url, evidence_root=tmp_path / "evidence")
    try:
        sess.start()
    except BrowserError as exc:
        pytest.skip(f"No usable Chromium in this environment: {exc}")
    try:
        sess.begin("T1")
        yield sess
    finally:
        sess.close()
