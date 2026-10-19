"""Keeps credentials out of what SpecPilot stores, streams and reports.

Two jobs:

* :func:`redact` masks credential-shaped text (API keys, tokens, private keys, card and social
  security numbers) in everything written to reports and the live event stream.
* :func:`looks_secret` lets the browser layer refuse to type such a value into the application
  under test. SpecPilot only ever uses synthetic data.
"""

from __future__ import annotations

import re
from typing import Any

MASK = "[REDACTED]"

# Each pattern matches a credential format with very few false positives.
_TOKEN_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=\-]{16,}"),
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[^\"]*?(?:-----END [A-Z ]*PRIVATE KEY-----|(?=\")|$)"
    ),
]
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")


def _luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d *= 2
            d -= 9 if d > 9 else 0
        total += d
    return total % 10 == 0


def _mask_token(match: re.Match[str]) -> str:
    prefix = match.group(1) if match.lastindex else ""
    return f"{prefix}{MASK}"


def redact(text: str) -> str:
    """Return ``text`` with credential-shaped substrings replaced by ``[REDACTED]``."""
    for pattern in _TOKEN_PATTERNS:
        text = pattern.sub(_mask_token, text)
    text = _SSN.sub(MASK, text)
    return _CARD.sub(lambda m: MASK if _luhn(m.group(0)) else m.group(0), text)


def redact_obj(value: Any) -> Any:
    """Apply :func:`redact` to every string inside nested dicts and lists."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redact_obj(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_obj(v) for v in value]
    return value


def looks_secret(value: str) -> bool:
    """True for text that looks like a real credential and must never be typed into the app."""
    return any(p.search(value) for p in _TOKEN_PATTERNS) or bool(_SSN.search(value))
