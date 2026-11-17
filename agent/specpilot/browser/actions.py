"""The agent's action vocabulary, executed safely against a :class:`BrowserSession`."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from specpilot.browser.session import BrowserSession
from specpilot.schemas import Action, ActionKind, ActionResult
from specpilot.security import looks_secret

_REF = re.compile(r"^e\d+$")
_MAX_WAIT_MS = 5000
_SIZE = re.compile(r"^\s*(\d{3,4})\s*[xX×]\s*(\d{3,4})\s*$")


def _ok(message: str) -> ActionResult:
    return ActionResult(ok=True, message=message)


def _fail(message: str) -> ActionResult:
    return ActionResult(ok=False, message=message)


def _first_line(exc: BaseException) -> str:
    return (str(exc).strip().splitlines() or [exc.__class__.__name__])[0][:300]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _locate(session: BrowserSession, ref: str | None) -> Locator | None:
    ref = (ref or "").strip().strip("[]").strip()
    if not _REF.match(ref):
        return None
    locator = session.page.locator(f'[data-sp-ref="{ref}"]')
    return locator.first if locator.count() else None


def execute_action(session: BrowserSession, action: Action) -> ActionResult:
    """Run one action. Browser problems become a failed result the agent can react to."""
    blocked_before = len(session.blocked)
    try:
        result = _dispatch(session, action)
    except PlaywrightTimeout as exc:
        result = _fail(f"Timed out: {_first_line(exc)}")
    except PlaywrightError as exc:
        result = _fail(_first_line(exc))
    if len(session.blocked) > blocked_before:
        url = session.blocked[-1]
        host = urlparse(url).hostname
        return _fail(
            f"Blocked: navigation to {url} was refused because {host} is outside the "
            "allowed hosts for this test. Stay on the application under test."
        )
    return result


def _dispatch(session: BrowserSession, action: Action) -> ActionResult:  # noqa: C901
    page = session.page
    kind = action.kind

    if kind is ActionKind.NAVIGATE:
        target = urljoin(page.url, (action.value or "").strip())
        if not target.startswith(("http://", "https://")):
            return _fail("navigate needs an http(s) URL or a path such as /about")
        if not session.is_allowed(target):
            session.blocked.append(target)
            return _ok("")  # converted into a 'Blocked' failure by execute_action
        page.goto(target, wait_until="domcontentloaded")
        session.settle()
        return _ok(f"Navigated to {page.url}")

    if kind is ActionKind.BACK:
        page.go_back(wait_until="domcontentloaded")
        session.settle()
        return _ok(f"Went back to {page.url}")

    if kind is ActionKind.PRESS:
        key = (action.value or "").strip()
        if not key:
            return _fail("press needs a key name such as Enter or Escape")
        page.keyboard.press(key)
        session.settle()
        return _ok(f"Pressed {key}")

    if kind is ActionKind.SCROLL:
        direction = (action.value or "down").strip().lower()
        page.mouse.wheel(0, -600 if direction == "up" else 600)
        page.wait_for_timeout(200)
        return _ok(f"Scrolled {'up' if direction == 'up' else 'down'}")

    if kind is ActionKind.WAIT:
        ms = min(max(action.ms or 1000, 0), _MAX_WAIT_MS)
        page.wait_for_timeout(ms)
        return _ok(f"Waited {ms} ms")

    if kind is ActionKind.RESIZE:
        match = _SIZE.match(action.value or "")
        if not match:
            return _fail("resize needs WIDTHxHEIGHT in `value`, for example 480x800")
        width, height = int(match.group(1)), int(match.group(2))
        if not (200 <= width <= 3840 and 200 <= height <= 2160):
            return _fail("resize accepts widths 200-3840 and heights 200-2160")
        page.set_viewport_size({"width": width, "height": height})
        session.settle()
        return _ok(f"Viewport is now {width}x{height}")

    if kind is ActionKind.ASSERT_TEXT:
        needle = _norm(action.value or "")
        if not needle:
            return _fail("assert_text needs the text to look for in `value`")
        present = needle in _norm(page.inner_text("body"))
        holds = present == action.expect_present
        found = "found" if present else "NOT found"
        wanted = "present" if action.expect_present else "absent"
        verdict = "HOLDS" if holds else "DOES NOT HOLD"
        return ActionResult(
            ok=True,
            assertion=holds,
            message=f"assert_text {action.value!r}: {found} (expected {wanted}) -> {verdict}",
        )

    # --- actions on an element ---
    locator = _locate(session, action.ref)
    if locator is None:
        return _fail(
            f"Unknown element ref {action.ref!r}. Refs are re-issued after every action; "
            "use one from the latest observation."
        )

    if kind is ActionKind.CLICK:
        locator.click()
        session.settle()
        return _ok(f"Clicked [{action.ref}]. Page is now {page.url}")

    if kind is ActionKind.DOUBLE_CLICK:
        locator.dblclick()
        session.settle()
        return _ok(f"Double-clicked [{action.ref}]. Page is now {page.url}")

    if kind is ActionKind.TYPE:
        if action.value is None:
            return _fail("type needs the text to enter in `value`")
        if looks_secret(action.value):
            return _fail(
                "Refused: the value looks like a real credential. Use synthetic test data only."
            )
        locator.fill(action.value)
        if action.submit:
            locator.press("Enter")
            session.settle()
        return _ok(f"Typed into [{action.ref}]" + (" and pressed Enter" if action.submit else ""))

    if kind is ActionKind.SELECT:
        choice = action.value or ""
        try:
            locator.select_option(label=choice, timeout=2000)
        except PlaywrightError:
            locator.select_option(value=choice)
        session.settle()
        return _ok(f"Selected {choice!r} in [{action.ref}]")

    return _fail(f"Unsupported action: {kind.value}")
