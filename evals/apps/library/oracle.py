"""Deterministic checks of every checkable criterion in the ShelfLife PRD (no model)."""

from __future__ import annotations

from collections.abc import Callable

from playwright.sync_api import Page

LIMIT_MESSAGE = "Loan limit reached (3 books)"


def _book(page: Page, book_id: str):  # noqa: ANN202 - a Playwright locator
    return page.locator(f'.book[data-id="{book_id}"]')


def _borrow(page: Page, title: str) -> None:
    page.get_by_role("button", name=f"Borrow {title}").click()


def _copies(page: Page, book_id: str) -> str:
    return _book(page, book_id).locator(".copies").inner_text().strip()


def _loans(page: Page) -> list[str]:
    return [t.strip() for t in page.locator("#loans li").all_inner_texts()]


def _fine(page: Page, base: str, days: int) -> str:
    page.goto(base + "/fines")
    page.fill("#days", str(days))
    page.get_by_role("button", name="Calculate fine").click()
    return page.locator("#fine").inner_text().strip()


def r1_c1(page: Page, base: str) -> bool:
    expected = {
        "garden": ("The Silent Garden", "Mara Quinn", "2"),
        "river": ("River of Glass", "Tomas Reyes", "1"),
        "atlas": ("Atlas of Small Things", "Ines Park", "3"),
        "trains": ("Night Trains", "Colm Hart", "0"),
        "lanterns": ("Paper Lanterns", "Yuki Mori", "4"),
    }
    if page.locator(".book").count() != 5:
        return False
    for book_id, (title, author, copies) in expected.items():
        text = _book(page, book_id).inner_text()
        if title not in text or author not in text or f"Available: {copies}" not in text:
            return False
    return True


def r2_c1(page: Page, base: str) -> bool:
    page.fill("#search", "silent")
    return page.locator(".book").count() == 1 and "The Silent Garden" in page.inner_text("#books")


def r2_c2(page: Page, base: str) -> bool:
    page.fill("#search", "zzz")
    return page.locator("#none").is_visible() and page.locator(".book").count() == 0


def r3_c1(page: Page, base: str) -> bool:
    _borrow(page, "The Silent Garden")
    loans = _loans(page)
    return (
        len(loans) == 1
        and "The Silent Garden" in loans[0]
        and "Due in 14 days" in loans[0]
        and _copies(page, "garden") == "Available: 1"
    )


def r4_c1(page: Page, base: str) -> bool:
    for title in ("The Silent Garden", "River of Glass", "Atlas of Small Things"):
        _borrow(page, title)
    _borrow(page, "Paper Lanterns")
    return page.locator("#msg").inner_text().strip() == LIMIT_MESSAGE and len(_loans(page)) == 3


def r5_c1(page: Page, base: str) -> bool:
    button = _book(page, "trains").get_by_role("button")
    return button.is_disabled() and button.inner_text().strip() == "Unavailable"


def r6_c1(page: Page, base: str) -> bool:
    _borrow(page, "The Silent Garden")
    page.get_by_role("button", name="Return The Silent Garden").click()
    return _loans(page) == [] and _copies(page, "garden") == "Available: 2"


def r7_c1(page: Page, base: str) -> bool:
    return _fine(page, base, 4) == "$1.00"


def r7_c2(page: Page, base: str) -> bool:
    return _fine(page, base, 30) == "$5.00"


CHECKS: dict[str, Callable[[Page, str], bool]] = {
    "R1.C1": r1_c1,
    "R2.C1": r2_c1,
    "R2.C2": r2_c2,
    "R3.C1": r3_c1,
    "R4.C1": r4_c1,
    "R5.C1": r5_c1,
    "R6.C1": r6_c1,
    "R7.C1": r7_c1,
    "R7.C2": r7_c2,
}
