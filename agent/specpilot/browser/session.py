"""Playwright session: one isolated browser context per criterion, plus evidence capture."""

from __future__ import annotations

from pathlib import Path
from types import TracebackType
from urllib.parse import urlparse

from playwright.sync_api import (
    Browser,
    BrowserContext,
    ConsoleMessage,
    Dialog,
    Page,
    Playwright,
    Request,
    Response,
    Route,
    sync_playwright,
)
from playwright.sync_api import Error as PlaywrightError

from specpilot.browser.observe import capture
from specpilot.config import Settings
from specpilot.schemas import Observation

_IGNORED_FAILURES = ("net::ERR_ABORTED", "NS_BINDING_ABORTED")


class BrowserError(RuntimeError):
    """The browser could not be started, or the page became unusable."""


def _first_line(exc: BaseException) -> str:
    return (str(exc).strip().splitlines() or [exc.__class__.__name__])[0][:300]


class BrowserSession:
    """Owns the browser. ``begin()`` starts a clean context for each criterion."""

    def __init__(self, settings: Settings, base_url: str, evidence_root: Path | None = None):
        self.settings = settings
        self.base_url = base_url
        self.evidence_root = evidence_root
        host = (urlparse(base_url).hostname or "").lower()
        self.allowed_hosts = {host, *settings.allowed_host_list}

        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._criterion_id = "session"
        self._cursor = (0, 0, 0)

        self.console_errors: list[str] = []
        self.failed_requests: list[str] = []
        self.dialogs: list[str] = []
        self.blocked: list[str] = []
        self.last_screenshot: bytes | None = None

    # ----- lifecycle -------------------------------------------------------

    def __enter__(self) -> BrowserSession:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def start(self) -> None:
        if self._browser is not None:
            return
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(
                headless=self.settings.headless,
                executable_path=self.settings.browser_executable_path or None,
                args=self.settings.browser_arg_list,
            )
        except PlaywrightError as exc:
            self._pw.stop()
            self._pw = None
            raise BrowserError(
                f"Could not launch Chromium ({_first_line(exc)}). "
                "Run `playwright install chromium`, or set SPECPILOT_BROWSER_EXECUTABLE_PATH."
            ) from exc

    def close(self) -> None:
        for closer in (self._close_context, self._close_browser, self._stop_playwright):
            try:
                closer()
            except PlaywrightError:
                pass

    def _close_context(self) -> None:
        if self._context is not None:
            self._context.close()
        self._context = self._page = None

    def _close_browser(self) -> None:
        if self._browser is not None:
            self._browser.close()
        self._browser = None

    def _stop_playwright(self) -> None:
        if self._pw is not None:
            self._pw.stop()
        self._pw = None

    # ----- per-criterion context -------------------------------------------

    def begin(self, criterion_id: str) -> None:
        """Fresh context (no cookies/storage from earlier criteria), opened on the app."""
        self.start()
        assert self._browser is not None
        self._close_context()
        context = self._browser.new_context(
            viewport={
                "width": self.settings.viewport_width,
                "height": self.settings.viewport_height,
            },
            ignore_https_errors=True,
            locale="en-US",
        )
        context.set_default_timeout(self.settings.action_timeout_ms)
        context.set_default_navigation_timeout(self.settings.navigation_timeout_ms)
        context.route("**/*", self._route)
        context.on("page", self._adopt)
        self._context = context
        self._criterion_id = criterion_id
        self.console_errors, self.failed_requests = [], []
        self.dialogs, self.blocked = [], []
        self._cursor = (0, 0, 0)
        self.last_screenshot = None
        self._adopt(context.new_page())
        try:
            self.goto(self.base_url)
        except PlaywrightError as exc:
            raise BrowserError(f"Could not open {self.base_url}: {_first_line(exc)}") from exc

    @property
    def page(self) -> Page:
        if self._page is None or self._page.is_closed():
            raise BrowserError("The page is closed. Call begin() first.")
        return self._page

    # ----- guards and listeners --------------------------------------------

    def is_allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme in {"about", "data", "blob"}:
            return True
        return parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() in (
            self.allowed_hosts
        )

    def _route(self, route: Route, request: Request) -> None:
        try:
            is_top_navigation = (
                request.is_navigation_request() and request.frame.parent_frame is None
            )
            if is_top_navigation and not self.is_allowed(request.url):
                self.blocked.append(request.url)
                route.abort("blockedbyclient")
                return
            route.continue_()
        except PlaywrightError:
            pass  # the page went away while the request was in flight

    def _adopt(self, page: Page) -> None:
        self._page = page
        page.on("console", self._on_console)
        page.on("pageerror", lambda e: self.console_errors.append(f"Uncaught: {e}"[:300]))
        page.on("requestfailed", self._on_request_failed)
        page.on("response", self._on_response)
        page.on("dialog", self._on_dialog)

    def _on_console(self, msg: ConsoleMessage) -> None:
        if msg.type == "error" and not msg.text.startswith("Failed to load resource"):
            self.console_errors.append(msg.text[:300])

    def _on_request_failed(self, request: Request) -> None:
        failure = request.failure or ""
        if any(token in failure for token in _IGNORED_FAILURES) or "favicon" in request.url:
            return
        if request.url in self.blocked:
            return
        self.failed_requests.append(f"{request.method} {request.url} failed: {failure}"[:300])

    def _on_response(self, response: Response) -> None:
        if response.status >= 400 and "favicon" not in response.url:
            self.failed_requests.append(
                f"HTTP {response.status} {response.request.method} {response.url}"[:300]
            )

    def _on_dialog(self, dialog: Dialog) -> None:
        self.dialogs.append(f"{dialog.type}: {dialog.message}"[:300])
        try:
            dialog.accept()
        except PlaywrightError:
            pass

    # ----- navigation helpers ----------------------------------------------

    def goto(self, url: str) -> None:
        self.page.goto(url, wait_until="domcontentloaded")
        self.settle()

    def settle(self) -> None:
        """Give the page a moment to finish loading and rendering after an action."""
        page = self.page
        for state, timeout in (("domcontentloaded", 3000), ("networkidle", 1500)):
            try:
                page.wait_for_load_state(state, timeout=timeout)  # type: ignore[arg-type]
            except PlaywrightError:
                pass
        try:
            page.wait_for_timeout(120)
        except PlaywrightError:
            pass

    # ----- observation ------------------------------------------------------

    def observe(self, step: int) -> Observation:
        page = self.page
        try:
            snap = capture(page, self.settings.max_elements)
        except PlaywrightError:
            self.settle()  # a navigation was in flight; try once more
            try:
                snap = capture(page, self.settings.max_elements)
            except PlaywrightError as exc:
                raise BrowserError(f"Could not read the page: {_first_line(exc)}") from exc

        shot_path = self._screenshot(step)
        c0, f0, d0 = self._cursor
        self._cursor = (len(self.console_errors), len(self.failed_requests), len(self.dialogs))
        return Observation(
            url=snap.url,
            title=snap.title,
            visible_text=snap.text,
            headings=snap.headings,
            elements=snap.elements,
            total_elements=snap.total,
            screenshot_path=shot_path,
            console_errors=self.console_errors[c0:],
            failed_requests=self.failed_requests[f0:],
            dialogs=self.dialogs[d0:],
        )

    def _screenshot(self, step: int) -> str | None:
        try:
            data = self.page.screenshot(type="jpeg", quality=70)
        except PlaywrightError:
            self.last_screenshot = None
            return None
        self.last_screenshot = data
        if self.evidence_root is None:
            return None
        rel = f"{self._criterion_id}/step-{step:03d}.jpg"
        target = self.evidence_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return rel
