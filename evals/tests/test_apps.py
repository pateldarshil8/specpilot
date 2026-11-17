"""Every benchmark app: its files agree with each other, and its labels are true.

The first group needs no browser. The second drives each app with the deterministic oracle checks
(no model) to prove the clean version is correct and the buggy one is broken exactly as labelled.
"""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import Browser

from evals import apps
from evals.apps import common
from evals.scoring import AppLabels, load_labels
from specpilot.schemas import ParsedSpec

NAMES = apps.app_names()


def _norm(text: str) -> str:
    return " ".join(text.split())


def _labels(app: str) -> AppLabels:
    return load_labels(apps.APPS_DIR / app / "labels.json")


def _spec(app: str) -> ParsedSpec:
    return ParsedSpec.model_validate_json((apps.APPS_DIR / app / "spec.json").read_text())


def test_there_are_apps():
    assert len(NAMES) >= 1


@pytest.mark.parametrize("app", NAMES)
def test_spec_labels_and_prd_agree(app):
    spec, labels = _spec(app), _labels(app)
    prd = _norm((apps.APPS_DIR / app / "PRD.md").read_text())
    criteria = spec.all_criteria()
    assert 6 <= len(spec.requirements) <= 10
    assert [c.id for c in criteria] == sorted(
        {c.id for c in criteria}, key=lambda i: [int(n) for n in re.findall(r"\d+", i)]
    )
    assert {c.id for c in criteria} == set(labels.criteria)
    for c in criteria:
        assert c.requirement_id == c.id.split(".")[0]
        assert c.source_excerpt and _norm(c.source_excerpt) in prd, (
            f"{c.id}: excerpt is not in the PRD"
        )
        assert (c.verifiability == "limited") == (labels.criteria[c.id] == "unverified"), c.id


@pytest.mark.parametrize("app", NAMES)
def test_every_assistant_defect_is_marked_once_in_the_source(app):
    source = (apps.APPS_DIR / app / "server.py").read_text()
    for defect in _labels(app).defects:
        if defect.author == "assistant":
            assert len(re.findall(rf"# DEFECT {defect.id}\b", source)) == 1, defect.id


@pytest.mark.parametrize("app", NAMES)
def test_served_pages_do_not_reveal_which_version_they_are(app):
    server = apps.load_module(app, "server")
    for pages in (server.build(False), server.build(True)):
        for _, _, body in pages.values():
            assert "DEFECT" not in body and "buggy" not in body.lower()


@pytest.mark.parametrize("app", NAMES)
def test_the_two_versions_differ(app):
    server = apps.load_module(app, "server")
    assert server.build(False) != server.build(True)


def _results(browser: Browser, app: str, buggy: bool) -> dict[str, bool]:
    server = apps.load_module(app, "server")
    checks = apps.load_module(app, "oracle").CHECKS
    out: dict[str, bool] = {}
    with common.serving(server.build(buggy)) as base:
        for cid, check in checks.items():
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            try:
                page = context.new_page()
                page.goto(base + "/")
                out[cid] = check(page, base)
            finally:
                context.close()
    return out


@pytest.mark.parametrize("app", NAMES)
def test_oracle_covers_every_checkable_criterion(app):
    checks = apps.load_module(app, "oracle").CHECKS
    labels = _labels(app)
    checkable = {cid for cid, expected in labels.criteria.items() if expected == "passed"}
    assert set(checks) == checkable


@pytest.mark.parametrize("app", NAMES)
def test_the_clean_version_meets_every_checkable_criterion(browser, app):
    results = _results(browser, app, buggy=False)
    assert [cid for cid, ok in results.items() if not ok] == []


@pytest.mark.parametrize("app", NAMES)
def test_the_buggy_version_breaks_exactly_the_labelled_criteria(browser, app):
    labels = _labels(app)
    results = _results(browser, app, buggy=True)
    # Defects added by the user are not covered by the assistant's oracle; leave their criteria out.
    skip = {c for d in labels.defects if d.author == "user" for c in d.criteria}
    broken = {cid for cid, ok in results.items() if not ok} - skip
    labelled = {c for d in labels.defects if d.author == "assistant" for c in d.criteria}
    assert broken == labelled
    assert json.dumps(sorted(broken))  # readable on failure
