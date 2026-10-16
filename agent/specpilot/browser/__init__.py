"""Browser automation (Playwright)."""

from specpilot.browser.actions import execute_action
from specpilot.browser.session import BrowserError, BrowserSession

__all__ = ["BrowserError", "BrowserSession", "execute_action"]
