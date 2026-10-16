from helpers import find

from specpilot.browser import execute_action
from specpilot.schemas import Action, ActionKind


def act(session, kind, **kw):
    return execute_action(session, Action(kind=kind, **kw))


def test_type_select_click_flow_changes_the_page(session):
    obs = session.observe(0)
    assert act(session, ActionKind.TYPE, ref=find(obs, "Quantity"), value="3").ok
    assert act(session, ActionKind.SELECT, ref=find(obs, "Color"), value="Blue").ok
    assert act(session, ActionKind.CLICK, ref=find(obs, "Add to cart")).ok
    assert "Added 3 Blue" in session.observe(1).visible_text


def test_negative_input_shows_the_validation_message(session):
    obs = session.observe(0)
    act(session, ActionKind.TYPE, ref=find(obs, "Quantity"), value="0")
    act(session, ActionKind.CLICK, ref=find(obs, "Add to cart"))
    assert "Quantity must be at least 1" in session.observe(1).visible_text


def test_unknown_and_malformed_refs_fail_softly(session):
    session.observe(0)
    for ref in ("e9999", "button", None, "e1; drop"):
        result = act(session, ActionKind.CLICK, ref=ref)
        assert not result.ok and "Unknown element ref" in result.message


def test_assert_text_reports_holds_and_does_not_hold(session):
    session.observe(0)
    ok = act(session, ActionKind.ASSERT_TEXT, value="fixture   SHOP")
    assert ok.ok and ok.assertion is True
    absent = act(session, ActionKind.ASSERT_TEXT, value="Nonexistent", expect_present=False)
    assert absent.assertion is True
    bad = act(session, ActionKind.ASSERT_TEXT, value="Nonexistent")
    assert bad.ok and bad.assertion is False and "DOES NOT HOLD" in bad.message


def test_navigation_and_back(session, site_url):
    obs = session.observe(0)
    act(session, ActionKind.CLICK, ref=find(obs, "About"))
    assert session.page.url.endswith("/about.html")
    assert act(session, ActionKind.BACK).ok
    assert session.page.url.rstrip("/") == site_url
    assert act(session, ActionKind.NAVIGATE, value="/about.html").ok


def test_navigation_outside_the_allowed_hosts_is_blocked(session):
    result = act(session, ActionKind.NAVIGATE, value="http://outside.invalid/secret")
    assert not result.ok and "Blocked" in result.message
    assert session.blocked == ["http://outside.invalid/secret"]


def test_clicking_an_external_link_is_blocked_too(session):
    obs = session.observe(0)
    result = act(session, ActionKind.CLICK, ref=find(obs, "External"))
    assert not result.ok and "Blocked" in result.message


def test_console_errors_failed_requests_and_dialogs_are_captured(session):
    obs = session.observe(0)
    act(session, ActionKind.CLICK, ref=find(obs, "Trigger error"))
    act(session, ActionKind.CLICK, ref=find(obs, "Load data"))
    act(session, ActionKind.CLICK, ref=find(obs, "Show alert"))
    after = session.observe(1)
    assert any("boom happened" in e for e in after.console_errors)
    assert any("HTTP 404" in r and "/api/missing" in r for r in after.failed_requests)
    assert any("Hello from alert" in d for d in after.dialogs)
    assert session.observe(2).console_errors == []  # only *new* problems are reported


def test_bad_arguments_are_reported_not_raised(session):
    assert not act(session, ActionKind.NAVIGATE, value="javascript:alert(1)").ok
    assert not act(session, ActionKind.PRESS).ok
    assert not act(session, ActionKind.ASSERT_TEXT, value="  ").ok
    assert act(session, ActionKind.WAIT, ms=999999).message == "Waited 5000 ms"


def test_each_criterion_gets_a_clean_context(session):
    obs = session.observe(0)
    act(session, ActionKind.TYPE, ref=find(obs, "Quantity"), value="7")
    session.begin("T2")
    fresh = session.observe(0)
    assert next(e for e in fresh.elements if e.name == "Quantity").value == ""
