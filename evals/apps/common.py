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


BASE_STYLE = """
body{font-family:system-ui,sans-serif;margin:0;color:#1c1c1c;background:#f6f7fb}
header{background:#27306b;color:#fff;padding:14px 24px}h1{margin:0;font-size:22px}
main{max-width:720px;margin:0 auto;padding:20px 24px;display:grid;gap:18px}
input[type=text],input[type=email],input[type=password],input[type=number]{padding:7px 9px;border:1px solid #8b90a8;border-radius:4px;width:16em;max-width:100%}
button{padding:7px 14px;border:0;border-radius:4px;background:#27306b;color:#fff;cursor:pointer}
button:disabled{background:#a3a7ba;cursor:not-allowed}
button[aria-pressed=true]{background:#b3541e}
.error{color:#a4261c;margin:4px 0;min-height:1.2em}
.field{display:grid;gap:4px;margin:0 0 12px}
ul{list-style:none;padding:0;margin:0}li{padding:8px 0;border-bottom:1px solid #dcdfe9;display:flex;gap:10px;align-items:center}
.grow{flex:1}.badge{background:#2f7d4a;color:#fff;border-radius:10px;padding:1px 8px;font-size:12px}
.banner{background:#e3f4e8;border:1px solid #2f7d4a;padding:10px 12px;border-radius:6px}
"""


def shell(title: str, body: str, script: str, style: str = BASE_STYLE) -> str:
    """One self-contained HTML page: heading bar, a main area and a script."""
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>{title}</title>"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<style>{style}</style></head>\n<body>\n<header><h1>{title}</h1></header>\n"
        f"<main>\n{body}\n</main>\n<script>\n{script}\n</script>\n</body></html>\n"
    )
