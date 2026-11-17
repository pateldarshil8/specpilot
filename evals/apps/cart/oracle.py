"""Deterministic checks of every criterion in the cart PRD, with no model involved.

They exist to prove the ground truth: the clean version must meet every checkable criterion, and
the buggy version must break exactly the ones labels.json says it breaks. R8.C1 is unverifiable
through the browser by design, so it has no check.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

QTY_MESSAGE = "Quantity must be between 1 and 10"


def _text(page: Page, selector: str) -> str:
    return page.locator(selector).first.inner_text().strip()


def _add(page: Page, product: str, qty: str) -> str:
    """Put a quantity in a product's field, press Add to cart and return its error text."""
    card = page.locator(f'.product[data-id="{product}"]')
    card.locator("[data-qty]").fill(qty)
    card.locator("[data-add]").click()
    return card.locator("[data-error]").inner_text().strip()


def _lines(page: Page) -> list[str]:
    return [t.strip() for t in page.locator("#lines li").all_inner_texts()]


def r1_c1(page: Page, base: str) -> bool:
    expected = {
        "notebook": ("Notebook", "$10.00"),
        "pen": ("Pen Set", "$4.50"),
        "backpack": ("Backpack", "$40.00"),
    }
    for pid, (name, price) in expected.items():
        card = page.locator(f'.product[data-id="{pid}"]')
        shown = card.inner_text()
        button = card.get_by_role("button", name=re.compile(r"Add .* to cart"))
        if name not in shown or price not in shown or button.count() != 1:
            return False
    return page.locator(".product").count() == 3


def r2_c1(page: Page, base: str) -> bool:
    error = _add(page, "notebook", "10")
    lines = _lines(page)
    return error == "" and len(lines) == 1 and "Notebook × 10" in lines[0] and "$100.00" in lines[0]


def r2_c2(page: Page, base: str) -> bool:
    return _add(page, "notebook", "11") == QTY_MESSAGE and _lines(page) == []


def r2_c3(page: Page, base: str) -> bool:
    return _add(page, "notebook", "0") == QTY_MESSAGE and _lines(page) == []


def r3_c1(page: Page, base: str) -> bool:
    _add(page, "notebook", "3")
    _add(page, "pen", "2")
    lines = _lines(page)
    return (
        len(lines) == 2
        and "$30.00" in lines[0]
        and "$9.00" in lines[1]
        and _text(page, "#subtotal") == "$39.00"
    )


def r4_c1(page: Page, base: str) -> bool:
    _add(page, "backpack", "2")
    page.fill("#coupon", "SAVE10")
    page.click("#coupon-form button")
    return _text(page, "#discount") == "-$8.00" and "applied" in _text(page, "#coupon-msg")


def r4_c2(page: Page, base: str) -> bool:
    _add(page, "notebook", "1")
    page.fill("#coupon", "BOGUS")
    page.click("#coupon-form button")
    return (
        _text(page, "#coupon-msg") == "Invalid coupon code" and _text(page, "#discount") == "$0.00"
    )


def r5_c1(page: Page, base: str) -> bool:
    _add(page, "notebook", "1")
    _add(page, "pen", "1")
    page.get_by_role("button", name="Remove Notebook").click()
    lines = _lines(page)
    return len(lines) == 1 and "Pen Set" in lines[0] and _text(page, "#subtotal") == "$4.50"


def r5_c2(page: Page, base: str) -> bool:
    return page.locator("#empty").is_visible() and page.locator("#checkout").is_disabled()


def r6_c1(page: Page, base: str) -> bool:
    _add(page, "notebook", "1")
    return _text(page, "#shipping") == "$5.00" and _text(page, "#total") == "$15.00"


def r6_c2(page: Page, base: str) -> bool:
    _add(page, "backpack", "1")
    _add(page, "notebook", "1")
    return (
        _text(page, "#subtotal") == "$50.00"
        and _text(page, "#shipping") == "$0.00"
        and _text(page, "#total") == "$50.00"
    )


def r7_c1(page: Page, base: str) -> bool:
    _add(page, "notebook", "1")
    page.click("#checkout")
    try:
        page.wait_for_url(re.compile(r".*/confirmation\?.*"), timeout=3000)
    except PlaywrightError:
        return False
    return "Order confirmed" in page.locator("h2").first.inner_text() and bool(
        re.fullmatch(r"QC-\d{4,}", _text(page, "#order"))
    )


CHECKS: dict[str, Callable[[Page, str], bool]] = {
    "R1.C1": r1_c1,
    "R2.C1": r2_c1,
    "R2.C2": r2_c2,
    "R2.C3": r2_c3,
    "R3.C1": r3_c1,
    "R4.C1": r4_c1,
    "R4.C2": r4_c2,
    "R5.C1": r5_c1,
    "R5.C2": r5_c2,
    "R6.C1": r6_c1,
    "R6.C2": r6_c2,
    "R7.C1": r7_c1,
}
