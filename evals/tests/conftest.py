import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, sync_playwright

# Make `import evals` work whether pytest runs from `agent/` or from the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    """One Chromium for the whole run. Without a browser the tests skip, except in CI."""
    options: dict[str, object] = {"headless": True}
    if path := os.environ.get("SPECPILOT_BROWSER_EXECUTABLE_PATH"):
        options["executable_path"] = path
    if args := os.environ.get("SPECPILOT_BROWSER_ARGS"):
        options["args"] = [a for a in args.split(",") if a]
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch(**options)  # type: ignore[arg-type]
    except Exception as exc:
        pw.stop()
        if os.environ.get("CI"):
            raise
        pytest.skip(f"Chromium is not available: {str(exc).splitlines()[0]}")
    try:
        yield browser
    finally:
        browser.close()
        pw.stop()
