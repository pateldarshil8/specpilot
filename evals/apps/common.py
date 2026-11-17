"""A tiny local web server for the benchmark apps: standard library only, no network access."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

# path -> (status, content type, body)
Page = tuple[int, str, str]

NOT_FOUND: Page = (
    404,
    "text/html; charset=utf-8",
    "<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Not found</title></head>"
    "<body><h1>404</h1><p>Page not found</p><p><a href='/'>Back to the start</a></p></body></html>",
)


def html(body: str, status: int = 200) -> Page:
    return status, "text/html; charset=utf-8", body


@dataclass
class RunningServer:
    url: str
    _server: ThreadingHTTPServer
    _thread: threading.Thread

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def start(pages: dict[str, Page], port: int = 0) -> RunningServer:
    """Serve ``pages`` on localhost (an ephemeral port by default) until ``close`` is called."""

    class Handler(BaseHTTPRequestHandler):
        def _send(self, head_only: bool) -> None:
            path = urlsplit(self.path).path or "/"
            status, content_type, body = pages.get(path, NOT_FOUND)
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if not head_only:
                self.wfile.write(data)

        def do_GET(self) -> None:
            self._send(head_only=False)

        def do_HEAD(self) -> None:
            self._send(head_only=True)

        def log_message(self, *args: object) -> None:  # keep test and benchmark output clean
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # "localhost" rather than the numeric address, so the page origin looks like a normal dev site.
    return RunningServer(f"http://localhost:{server.server_address[1]}", server, thread)


@contextmanager
def serving(pages: dict[str, Page]) -> Iterator[str]:
    running = start(pages)
    try:
        yield running.url
    finally:
        running.close()
