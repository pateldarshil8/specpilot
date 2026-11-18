"""Deterministic checks of every checkable criterion in the TaskBoard PRD (no model)."""

from __future__ import annotations

from collections.abc import Callable

from playwright.sync_api import Page

REQUIRED = "Task title is required"
TOO_LONG = "Title must be 60 characters or fewer"


def _add(page: Page, title: str) -> str:
    page.fill("#title", title)
    page.get_by_role("button", name="Add task").click()
    return page.locator("#error").inner_text().strip()


def _items(page: Page) -> list[str]:
    return [t.strip() for t in page.locator("#tasks li .title").all_inner_texts()]


def _tick(page: Page, title: str) -> None:
    page.get_by_label(f"Complete {title}").check()


def _count(page: Page) -> str:
    return page.locator("#count").inner_text().strip()


def r1_c1(page: Page, base: str) -> bool:
    return (
        _add(page, "Buy milk") == ""
        and _items(page) == ["Buy milk"]
        and (page.input_value("#title") == "")
    )


def r1_c2(page: Page, base: str) -> bool:
    return _add(page, "   ") == REQUIRED and _items(page) == []


def r2_c1(page: Page, base: str) -> bool:
    title = "x" * 60
    return _add(page, title) == "" and _items(page) == [title]


def r2_c2(page: Page, base: str) -> bool:
    return _add(page, "x" * 61) == TOO_LONG and _items(page) == []


def r3_c1(page: Page, base: str) -> bool:
    _add(page, "A")
    _add(page, "B")
    _tick(page, "A")
    done = page.locator("#tasks li", has_text="A").first.inner_text()
    other = page.locator("#tasks li", has_text="B").first.inner_text()
    return "Done" in done and "Done" not in other


def r3_c2(page: Page, base: str) -> bool:
    for t in ("A", "B", "C"):
        _add(page, t)
    _tick(page, "B")
    return _count(page) == "2 open"


def _two_one_done(page: Page) -> None:
    _add(page, "Alpha")
    _add(page, "Beta")
    _tick(page, "Alpha")


def r4_c1(page: Page, base: str) -> bool:
    _two_one_done(page)
    page.get_by_role("button", name="Active").click()
    return _items(page) == ["Beta"]


def r4_c2(page: Page, base: str) -> bool:
    _two_one_done(page)
    page.get_by_role("button", name="Done", exact=True).click()
    return _items(page) == ["Alpha"]


def r5_c1(page: Page, base: str) -> bool:
    _add(page, "Alpha")
    _add(page, "Beta")
    page.get_by_role("button", name="Delete Alpha").click()
    return _items(page) == ["Beta"] and _count(page) == "1 open"


def r6_c1(page: Page, base: str) -> bool:
    _two_one_done(page)
    button = page.get_by_role("button", name="Clear completed")
    if button.count() != 1:
        return False
    button.click()
    return _items(page) == ["Beta"]


def r7_c1(page: Page, base: str) -> bool:
    _add(page, "Persistent")
    page.reload()
    return _items(page) == ["Persistent"]


CHECKS: dict[str, Callable[[Page, str], bool]] = {
    "R1.C1": r1_c1,
    "R1.C2": r1_c2,
    "R2.C1": r2_c1,
    "R2.C2": r2_c2,
    "R3.C1": r3_c1,
    "R3.C2": r3_c2,
    "R4.C1": r4_c1,
    "R4.C2": r4_c2,
    "R5.C1": r5_c1,
    "R6.C1": r6_c1,
    "R7.C1": r7_c1,
}
