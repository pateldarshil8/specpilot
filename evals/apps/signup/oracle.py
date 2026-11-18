"""Deterministic checks of every checkable criterion in the JoinUp PRD (no model)."""

from __future__ import annotations

from collections.abc import Callable

from playwright.sync_api import Page

GOOD_EMAIL = "ana@example.com"
GOOD_PASSWORD = "abcd1234"


def _fill(
    page: Page,
    email: str = GOOD_EMAIL,
    password: str = GOOD_PASSWORD,
    confirm: str | None = None,
    terms: bool = True,
) -> None:
    page.fill("#email", email)
    page.fill("#password", password)
    page.fill("#confirm", password if confirm is None else confirm)
    page.set_checked("#terms", terms)


def _submit(page: Page) -> None:
    page.get_by_role("button", name="Create account").click()


def _error(page: Page, name: str) -> str:
    return page.locator(f'[data-error="{name}"]').inner_text().strip()


def _banner_within(page: Page, ms: int) -> bool:
    try:
        page.locator("#banner").wait_for(state="visible", timeout=ms)
    except Exception:  # noqa: BLE001 - a timeout simply means the banner did not appear
        return False
    return True


def _rejected(page: Page, name: str, message: str) -> bool:
    """The message shows and, after a short wait, no banner has appeared."""
    _submit(page)
    shown = _error(page, name) == message
    return shown and not _banner_within(page, 2000)


def r1_c1(page: Page, base: str) -> bool:
    _fill(page, email="ana@example")
    return _rejected(page, "email", "Enter a valid email address")


def r2_c1(page: Page, base: str) -> bool:
    _fill(page, password="abc1234")
    return _rejected(page, "password", "Password must be at least 8 characters")


def r2_c2(page: Page, base: str) -> bool:
    _fill(page)
    _submit(page)
    # Accepted means no field error; the banner may be slow (that is R5.C1's concern, not this one).
    no_errors = all(_error(page, n) == "" for n in ("email", "password", "confirm", "terms"))
    return no_errors and _banner_within(page, 12000)


def r3_c1(page: Page, base: str) -> bool:
    _fill(page, confirm="different1")
    return _rejected(page, "confirm", "Passwords do not match")


def r4_c1(page: Page, base: str) -> bool:
    _fill(page, terms=False)
    return _rejected(page, "terms", "You must accept the terms")


def r5_c1(page: Page, base: str) -> bool:
    _fill(page)
    _submit(page)
    return _banner_within(page, 3000) and "Account created" in page.locator("#banner").inner_text()


def r6_c1(page: Page, base: str) -> bool:
    _fill(page, email="taken@example.com")
    return _rejected(page, "email", "That email is already registered")


def r7_c1(page: Page, base: str) -> bool:
    return page.get_attribute("#password", "type") == "password"


CHECKS: dict[str, Callable[[Page, str], bool]] = {
    "R1.C1": r1_c1,
    "R2.C1": r2_c1,
    "R2.C2": r2_c2,
    "R3.C1": r3_c1,
    "R4.C1": r4_c1,
    "R5.C1": r5_c1,
    "R6.C1": r6_c1,
    "R7.C1": r7_c1,
}
