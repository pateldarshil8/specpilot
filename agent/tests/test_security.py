import json

import pytest
from fastapi.testclient import TestClient
from helpers import find

from specpilot.api import RunManager, create_app
from specpilot.audit.store import RunStore
from specpilot.browser import execute_action
from specpilot.llm import LLMError
from specpilot.llm.usage import UsageTracker
from specpilot.report.builder import build_report
from specpilot.report.render import write_all
from specpilot.schemas import (
    Action,
    ActionKind,
    Criterion,
    CriterionVerdict,
    ParsedSpec,
    Requirement,
    Verdict,
    utcnow,
)
from specpilot.security import MASK, looks_secret, redact, redact_obj

KEY = "sk-ant-api03-" + "a1B2c3D4e5" * 4
GITHUB = "ghp_" + "x9Y8z7W6v5" * 3
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dBjftJeZ4CVPmB92K27uhbUJU1p1rwW"


@pytest.mark.parametrize(
    "secret",
    [
        KEY,
        GITHUB,
        JWT,
        "AKIAABCDEFGHIJKLMNOP",
        "xoxb-1234567890-abcdefghij",
        "Bearer abcdefghijklmnopqrstuvwxyz123456",
        "123-45-6789",
        "4242 4242 4242 4242",
        "4242424242424242",
    ],
)
def test_credential_shaped_text_is_masked(secret):
    out = redact(f"before {secret} after")
    assert secret not in out and MASK in out and out.startswith("before") and out.endswith("after")


def test_bearer_keeps_its_label():
    assert redact("Authorization: Bearer abcdefghijklmnopqrstuvwxyz123456") == (
        f"Authorization: Bearer {MASK}"
    )


@pytest.mark.parametrize(
    "text",
    [
        "Transfer 15000 USD to Savings",
        "Quantity must be at least 1",
        "Run 20261016-231500-ab12 finished",
        "Order 4111 1111 1111 1112 is not a valid card",
        "2026-10-17T00:40:00Z",
        "Balance: 8000.00",
    ],
)
def test_ordinary_text_is_left_alone(text):
    assert redact(text) == text


def test_private_key_block_is_masked_even_inside_json():
    block = "-----BEGIN RSA PRIVATE KEY-----\\nMIIEabc\\n-----END RSA PRIVATE KEY-----"
    payload = json.dumps({"a": "x"}).replace('"x"', f'"{block}"')
    out = redact(payload)
    assert "MIIEabc" not in out
    json.loads(out)  # still valid JSON

    truncated = '{"a": "-----BEGIN PRIVATE KEY-----\\nMIIEabc", "b": 1}'
    assert json.loads(redact(truncated))["b"] == 1


def test_redact_obj_walks_nested_data():
    data = {"msg": f"key {KEY}", "items": [{"x": GITHUB}, 5, None], "n": 3}
    out = redact_obj(data)
    assert KEY not in json.dumps(out) and GITHUB not in json.dumps(out)
    assert out["n"] == 3 and out["items"][1] == 5


def test_looks_secret_blocks_credentials_but_not_test_data():
    for bad in (KEY, GITHUB, JWT, "123-45-6789", f"password is {KEY}"):
        assert looks_secret(bad)
    for fine in ("hello", "15000", "demo@example.com", "4242 4242 4242 4242", "Test User"):
        assert not looks_secret(fine)


def test_the_agent_cannot_type_a_credential_into_the_app(session):
    obs = session.observe(0)
    refused = execute_action(
        session, Action(kind=ActionKind.TYPE, ref=find(obs, "Quantity"), value=KEY)
    )
    assert not refused.ok and "Refused" in refused.message
    allowed = execute_action(
        session, Action(kind=ActionKind.TYPE, ref=find(obs, "Quantity"), value="3")
    )
    assert allowed.ok


def make_report(observed: str):
    c = Criterion(id="R1.C1", requirement_id="R1", statement="s", expected_outcome="e")
    spec = ParsedSpec(title="T", requirements=[Requirement(id="R1", title="R", criteria=[c])])
    verdict = CriterionVerdict(
        criterion_id="R1.C1",
        requirement_id="R1",
        statement="s",
        expected="e",
        verdict=Verdict.FAILED,
        observed=observed,
        defect_title="Leaks a token",
    )
    return build_report(
        run_id="r",
        target_url="http://x.test",
        spec=spec,
        verdicts=[verdict],
        started_at=utcnow(),
        usage=UsageTracker(),
    )


def test_reports_on_disk_never_contain_credentials(tmp_path):
    report = make_report(f"The page printed {KEY} in the footer")
    store = RunStore(tmp_path)
    store.save_report(report)
    paths = write_all(report, tmp_path)
    for path in [tmp_path / "report.json", paths["markdown"], paths["html"]]:
        assert KEY not in path.read_text(encoding="utf-8"), path.name
    assert MASK in paths["markdown"].read_text(encoding="utf-8")
    assert store.load_report() is not None  # still valid JSON after masking
    assert paths["cost"].read_text(encoding="utf-8").startswith("stage,model,calls")


def test_live_events_and_errors_are_masked(tmp_path, settings):
    def broken(_settings):
        raise LLMError(f"401 invalid key {KEY}")

    s = settings.model_copy(update={"data_dir": str(tmp_path), "web_dist_dir": str(tmp_path)})
    client = TestClient(create_app(s, RunManager(s, llm_factory=broken)))
    run_id = client.post("/api/runs", json={"url": "http://x.test", "prd": "R1"}).json()["id"]
    import time

    for _ in range(100):
        meta = client.get(f"/api/runs/{run_id}").json()["meta"]
        if meta["status"] == "failed":
            break
        time.sleep(0.1)
    assert meta["status"] == "failed" and KEY not in json.dumps(meta) and MASK in meta["error"]
    with client.stream("GET", f"/api/runs/{run_id}/events") as resp:
        body = "".join(resp.iter_text())
    assert KEY not in body and MASK in body
