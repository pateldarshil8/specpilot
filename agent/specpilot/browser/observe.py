"""Page observation: a compact, LLM-friendly snapshot of the live DOM.

Every visible interactive element is tagged with a short ``data-sp-ref`` attribute (``e1``,
``e2``, ...). Refs are re-issued on every observation, so the model must always act on the
latest snapshot. Tagging is the only change SpecPilot makes to the page under test.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from playwright.sync_api import Page

from specpilot.schemas import ElementInfo

OBSERVE_JS = r"""
(max) => {
  const INTERACTIVE = [
    'a[href]', 'button', 'input:not([type=hidden])', 'select', 'textarea', 'summary',
    '[role=button]', '[role=link]', '[role=checkbox]', '[role=radio]', '[role=switch]',
    '[role=tab]', '[role=menuitem]', '[role=option]', '[role=combobox]', '[role=textbox]',
    '[contenteditable=""]', '[contenteditable="true"]', '[onclick]',
    '[tabindex]:not([tabindex="-1"])'
  ].join(',');
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return false;
    const s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity || '1') > 0;
  };
  const nameOf = (el) => {
    const aria = el.getAttribute('aria-label');
    if (aria) return clean(aria);
    const by = el.getAttribute('aria-labelledby');
    if (by) {
      const t = by.split(/\s+/).map((id) => document.getElementById(id)).filter(Boolean)
        .map((n) => clean(n.innerText)).join(' ');
      if (t) return t;
    }
    if (el.labels && el.labels.length) {
      const t = clean(Array.from(el.labels).map((l) => l.innerText).join(' '));
      if (t) return t;
    }
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (tag === 'input' && ['submit', 'button', 'reset'].includes(type)) return clean(el.value);
    if (tag === 'input' || tag === 'textarea') {
      const p = clean(el.getAttribute('placeholder'));
      if (p) return p;
    }
    if (tag === 'img') return clean(el.getAttribute('alt'));
    const inner = clean(el.innerText || el.textContent);
    if (inner) return inner.slice(0, 80);
    return clean(el.getAttribute('title') || el.getAttribute('name') || '');
  };
  const roleOf = (el) => {
    const explicit = el.getAttribute('role');
    if (explicit) return explicit;
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || 'text').toLowerCase();
    if (tag === 'a') return 'link';
    if (tag === 'button' || tag === 'summary') return 'button';
    if (tag === 'select') return 'combobox';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'input') {
      if (['submit', 'button', 'reset', 'image'].includes(type)) return 'button';
      if (['checkbox', 'radio'].includes(type)) return type;
      if (type === 'range') return 'slider';
      if (type === 'number') return 'spinbutton';
      if (type === 'search') return 'searchbox';
      return 'textbox';
    }
    if (el.isContentEditable) return 'textbox';
    return 'generic';
  };

  document.querySelectorAll('[data-sp-ref]').forEach((e) => e.removeAttribute('data-sp-ref'));
  const elements = [];
  let total = 0;
  for (const el of document.querySelectorAll(INTERACTIVE)) {
    if (!visible(el)) continue;
    total += 1;
    if (elements.length >= max) continue;
    const ref = 'e' + (elements.length + 1);
    el.setAttribute('data-sp-ref', ref);
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const info = {
      ref, tag, role: roleOf(el), name: nameOf(el), type,
      value: '', checked: null,
      disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
      href: tag === 'a' ? (el.getAttribute('href') || '') : '',
      options: [],
    };
    if (tag === 'select') {
      info.options = Array.from(el.options).slice(0, 12).map((o) => clean(o.text));
      info.value = el.selectedIndex >= 0 ? clean(el.options[el.selectedIndex].text) : '';
    } else if (tag === 'input' || tag === 'textarea') {
      if (type === 'password') info.value = el.value ? '********' : '';
      else if (!['checkbox', 'radio', 'submit', 'button', 'reset'].includes(type)) {
        info.value = (el.value || '').slice(0, 120);
      }
    }
    if (tag === 'input' && ['checkbox', 'radio'].includes(type)) info.checked = !!el.checked;
    else if (el.hasAttribute('aria-checked'))
      info.checked = el.getAttribute('aria-checked') === 'true';
    elements.push(info);
  }
  const headings = Array.from(document.querySelectorAll('h1, h2, h3'))
    .filter(visible).slice(0, 12).map((h) => clean(h.innerText)).filter(Boolean);
  return {
    url: location.href,
    title: document.title || '',
    text: document.body ? document.body.innerText : '',
    headings, elements, total,
  };
}
"""


@dataclass
class PageSnapshot:
    url: str
    title: str
    text: str
    headings: list[str] = field(default_factory=list)
    elements: list[ElementInfo] = field(default_factory=list)
    total: int = 0


def tidy_text(text: str, limit: int = 8000) -> str:
    """Collapse runs of blank space so the page text stays compact."""
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[:limit]


def capture(page: Page, max_elements: int) -> PageSnapshot:
    raw: dict[str, Any] = page.evaluate(OBSERVE_JS, max_elements)
    return PageSnapshot(
        url=raw["url"],
        title=raw["title"],
        text=tidy_text(raw["text"]),
        headings=raw["headings"],
        elements=[ElementInfo(**e) for e in raw["elements"]],
        total=raw["total"],
    )
