from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from scripted import scripted_llm, spec_json

from specpilot.api import RunManager, create_app
from specpilot.browser import BrowserError, BrowserSession
from specpilot.config import Settings
from specpilot.llm import LLMError


@pytest.fixture
def api_settings(settings: Settings, tmp_path: Path) -> Settings:
    return settings.model_copy(
        update={
            "data_dir": str(tmp_path / "data"),
            "max_steps_per_criterion": 8,
            "web_dist_dir": str(tmp_path / "no-dist"),
        }
    )


@pytest.fixture(scope="module")
def browser_ok(site_url: str) -> None:
    probe = Settings(_env_file=None, llm_provider="mock")
    import os

    updates = {}
    if path := os.environ.get("SPECPILOT_BROWSER_EXECUTABLE_PATH"):
        updates["browser_executable_path"] = path
    if args := os.environ.get("SPECPILOT_BROWSER_ARGS"):
        updates["browser_args"] = args
    sess = BrowserSession(probe.model_copy(update=updates), site_url)
    try:
        sess.start()
    except BrowserError as exc:
        pytest.skip(f"No usable Chromium in this environment: {exc}")
    finally:
        sess.close()


def wait_for(client: TestClient, run_id: str, status: set[str], timeout: float = 90) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        meta = client.get(f"/api/runs/{run_id}").json()["meta"]
        if meta["status"] in status:
            return meta
        time.sleep(0.2)
    raise AssertionError(f"run {run_id} never reached {status}")


def sse(client: TestClient, run_id: str, after: int = -1) -> list[dict]:
    events: list[dict] = []
    with client.stream("GET", f"/api/runs/{run_id}/events?after={after}") as resp:
        assert resp.headers["content-type"].startswith("text/event-stream")
        for line in resp.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


# ----- no browser needed ------------------------------------------------------------------


def test_health_reports_whether_a_key_is_configured(api_settings):
    client = TestClient(create_app(api_settings))
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["llm_provider"] == "mock" and body["ready"] is True
    needs_key = api_settings.model_copy(update={"llm_provider": "anthropic"})
    no_key = needs_key.model_copy(update={"anthropic_api_key": None})
    assert TestClient(create_app(no_key)).get("/api/health").json()["ready"] is False


@pytest.mark.parametrize(
    "url", ["", "ftp://x.test", "javascript:alert(1)", "not a url", "//x.test"]
)
def test_bad_targets_are_rejected(api_settings, url):
    client = TestClient(create_app(api_settings))
    resp = client.post("/api/runs", json={"url": url, "prd": "something"})
    assert resp.status_code == 422


def test_empty_and_oversized_prds_are_rejected(api_settings):
    small = api_settings.model_copy(update={"web_max_prd_chars": 10})
    client = TestClient(create_app(small))
    assert client.post("/api/runs", json={"url": "http://x.test", "prd": "  "}).status_code == 422
    assert (
        client.post("/api/runs", json={"url": "http://x.test", "prd": "x" * 11}).status_code == 422
    )


def test_unknown_and_malicious_run_ids_are_404(api_settings):
    client = TestClient(create_app(api_settings))
    for run_id in ["nope", "20260101-000000-abcd", "..%2F..%2Fetc"]:
        assert client.get(f"/api/runs/{run_id}").status_code == 404
        assert client.get(f"/api/runs/{run_id}/events").status_code == 404
    assert client.post("/api/runs/nope/cancel").status_code == 404


def test_a_failure_to_start_is_reported_not_lost(api_settings):
    def no_key(_settings):
        raise LLMError("ANTHROPIC_API_KEY is not set.")

    client = TestClient(create_app(api_settings, RunManager(api_settings, llm_factory=no_key)))
    run_id = client.post("/api/runs", json={"url": "http://x.test", "prd": "R1"}).json()["id"]
    meta = wait_for(client, run_id, {"failed"})
    assert "ANTHROPIC_API_KEY" in meta["error"]
    kinds = [e["type"] for e in sse(client, run_id)]
    assert kinds[-1] == "end" and "error" in kinds
    listed = client.get("/api/runs").json()
    assert [r["id"] for r in listed] == [run_id]


def test_dashboard_placeholder_when_not_built(api_settings):
    resp = TestClient(create_app(api_settings)).get("/")
    assert resp.status_code == 200 and "not built" in resp.text


def test_dashboard_is_served_when_built(api_settings, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>dash</html>")
    (dist / "assets" / "app.js").write_text("1")
    (tmp_path / "secret.txt").write_text("secret")
    client = TestClient(create_app(api_settings.model_copy(update={"web_dist_dir": str(dist)})))
    assert "dash" in client.get("/").text
    assert client.get("/assets/app.js").text == "1"
    assert "dash" in client.get("/runs/whatever").text  # client-side routes fall back to the app
    assert client.get("/api/unknown").status_code == 404
    assert "secret" not in client.get("/..%2Fsecret.txt").text


# ----- with a browser ---------------------------------------------------------------------


def start(client: TestClient, site_url: str, **extra) -> str:
    body = {"url": site_url, "prd": spec_json(), **extra}
    resp = client.post("/api/runs", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_full_run_streams_events_and_serves_evidence(api_settings, site_url, browser_ok):
    client = TestClient(
        create_app(api_settings, RunManager(api_settings, llm_factory=lambda s: scripted_llm()))
    )
    run_id = start(client, site_url)
    meta = wait_for(client, run_id, {"completed", "failed"})
    assert meta["status"] == "completed", meta
    assert meta["spec_title"] == "Fixture Shop" and meta["criteria_total"] == 1

    detail = client.get(f"/api/runs/{run_id}").json()
    assert detail["summary"]["passed"] == 1 and detail["summary"]["coverage"] == 1.0
    assert detail["criteria"][0]["id"] == "R1.C1"
    assert detail["verdicts"][0]["verdict"] == "passed"
    assert detail["cost"]["total_calls"] == 6

    events = sse(client, run_id)
    kinds = [e["type"] for e in events]
    for expected in ["queued", "started", "criterion_started", "step", "criterion_finished", "end"]:
        assert expected in kinds, kinds
    assert kinds[-1] == "end" and [e["id"] for e in events] == list(range(len(events)))
    assert sse(client, run_id, after=events[-2]["id"])[0]["type"] == "end"  # resume mid-stream

    shot = next(e["screenshot"] for e in events if e["type"] == "step" and e["screenshot"])
    image = client.get(f"/api/runs/{run_id}/files/{shot}")
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"

    for name, kind in [("report.html", "text/html"), ("report.md", "text/markdown")]:
        resp = client.get(f"/api/runs/{run_id}/{name}")
        assert resp.status_code == 200 and resp.headers["content-type"].startswith(kind)
    assert (
        "default-src 'none'"
        in client.get(f"/api/runs/{run_id}/report.html").headers["content-security-policy"]
    )
    assert (
        client.get(f"/api/runs/{run_id}/report.json").json()["verdicts"][0]["verdict"] == "passed"
    )
    assert client.get(f"/api/runs/{run_id}/report.exe").status_code == 404


def test_evidence_endpoint_blocks_escapes_and_other_file_types(api_settings, site_url, browser_ok):
    client = TestClient(
        create_app(api_settings, RunManager(api_settings, llm_factory=lambda s: scripted_llm()))
    )
    run_id = start(client, site_url)
    wait_for(client, run_id, {"completed", "failed"})
    runs_dir = Path(api_settings.data_dir) / "runs"
    (runs_dir / "other.json").write_text('{"secret": true}')
    base = f"/api/runs/{run_id}/files"
    assert client.get(f"{base}/..%2Fother.json").status_code == 404
    assert client.get(f"{base}/..%2F..%2Fother.json").status_code == 404
    assert client.get(f"{base}/prd.txt").status_code == 404  # not an evidence type
    assert client.get(f"{base}/spec.json").status_code == 200


def test_cancelling_a_queued_and_a_running_run(api_settings, site_url, browser_ok):
    gate = threading.Event()

    def slow_factory(_settings):
        gate.wait(30)
        return scripted_llm()

    manager = RunManager(api_settings, llm_factory=slow_factory)
    client = TestClient(create_app(api_settings, manager))
    first = start(client, site_url)
    wait_for(client, first, {"running"})
    second = start(client, site_url)  # only one slot: this one waits in the queue
    assert client.get(f"/api/runs/{second}").json()["meta"]["status"] == "queued"

    assert client.post(f"/api/runs/{second}/cancel").status_code == 202
    assert wait_for(client, second, {"cancelled"})["status"] == "cancelled"

    assert client.post(f"/api/runs/{first}/cancel").status_code == 202
    gate.set()
    meta = wait_for(client, first, {"cancelled", "completed", "failed"})
    assert meta["status"] == "cancelled"
    detail = client.get(f"/api/runs/{first}").json()
    assert detail["verdicts"][0]["verdict"] == "unverified"
    assert "cancelled" in detail["verdicts"][0]["unverified_reason"]
    assert any("cancelled" in n for n in detail["notes"])


def test_finished_runs_survive_a_restart(api_settings, site_url, browser_ok):
    manager = RunManager(api_settings, llm_factory=lambda s: scripted_llm())
    client = TestClient(create_app(api_settings, manager))
    run_id = start(client, site_url)
    wait_for(client, run_id, {"completed", "failed"})

    again = TestClient(create_app(api_settings))  # a new process: nothing in memory
    assert again.get(f"/api/runs/{run_id}").json()["meta"]["status"] == "completed"
    assert sse(again, run_id)[-1]["type"] == "end"
    assert [r["id"] for r in again.get("/api/runs").json()] == [run_id]

    # an interrupted run (status never finished) is reported as failed, not as running forever
    stuck = Path(api_settings.data_dir) / "runs" / "20260101-000000-abcd"
    stuck.mkdir()
    (stuck / "run.json").write_text(
        json.dumps({"id": stuck.name, "target_url": "http://x.test", "status": "running"})
    )
    assert again.get(f"/api/runs/{stuck.name}").json()["meta"]["status"] == "failed"
