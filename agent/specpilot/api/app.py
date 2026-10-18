"""The FastAPI application: JSON endpoints, a server-sent-events stream and the built dashboard."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from specpilot import __version__
from specpilot.api.runs import (
    InvalidRun,
    RunManager,
    RunMeta,
    RunNotFound,
    RunOptions,
    RunStatus,
)
from specpilot.audit.store import RunStore
from specpilot.config import Settings, get_settings
from specpilot.schemas import CostSummary, CriterionVerdict, RunReport, Verdict

HEARTBEAT_S = 15.0
EVIDENCE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".json": "application/json",
    ".jsonl": "application/x-ndjson",
}
REPORT_CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'"
REPORT_FILES = {
    "report.html": "text/html; charset=utf-8",
    "report.md": "text/markdown; charset=utf-8",
    "report.json": "application/json",
}


class NewRun(BaseModel):
    url: str = Field(description="URL of the web application under test.")
    prd: str = Field(description="The product requirements, as text.")
    only: list[str] | None = Field(default=None, description="Criterion or requirement ids.")
    limit: int | None = Field(default=None, ge=1, le=500)
    replay: bool = True
    max_cost_usd: float | None = Field(default=None, gt=0, le=1000)


def _default_dist() -> Path:
    return Path(__file__).resolve().parents[2] / "web" / "dist"


def _summary(report: RunReport) -> dict[str, Any]:
    return {
        "passed": report.count(Verdict.PASSED),
        "failed": report.count(Verdict.FAILED),
        "unverified": report.count(Verdict.UNVERIFIED),
        "total": len(report.verdicts),
        "pass_rate": report.pass_rate,
        "coverage": report.coverage,
    }


def create_app(settings: Settings | None = None, manager: RunManager | None = None) -> FastAPI:
    settings = settings or get_settings()
    runs = manager or RunManager(settings)
    app = FastAPI(title="SpecPilot", version=__version__)
    app.state.runs = runs
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.web_cors_origin_list,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.exception_handler(RunNotFound)
    async def _not_found(_: Request, exc: RunNotFound) -> JSONResponse:
        return JSONResponse({"detail": "Run not found."}, status_code=404)

    @app.exception_handler(InvalidRun)
    async def _invalid(_: Request, exc: InvalidRun) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    # ----- basics ---------------------------------------------------------------------------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        needs_key = settings.llm_provider.lower() == "anthropic"
        return {
            "status": "ok",
            "version": __version__,
            "llm_provider": settings.llm_provider,
            "model": settings.llm_model,
            "ready": not needs_key or bool(settings.anthropic_api_key),
            "api_key_set": bool(settings.anthropic_api_key),
        }

    # ----- runs -----------------------------------------------------------------------------

    @app.post("/api/runs", status_code=201)
    def create_run(body: NewRun) -> RunMeta:
        options = RunOptions(
            only=[s.strip() for s in (body.only or []) if s.strip()] or None,
            limit=body.limit,
            replay=body.replay,
            max_cost_usd=body.max_cost_usd,
        )
        return runs.create(body.url, body.prd, options)

    @app.get("/api/runs")
    def list_runs() -> list[RunMeta]:
        return runs.list_runs()

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str) -> dict[str, Any]:
        meta = runs.get(run_id)
        store = RunStore(runs.run_dir(run_id))
        spec = store.load_spec()
        report = store.load_report()
        verdicts: list[CriterionVerdict]
        if report:
            verdicts = report.verdicts
        else:
            verdicts = [
                v
                for c in (spec.all_criteria() if spec else [])
                if (v := store.load_verdict(c.id)) is not None
            ]
        view = report or RunReport(
            run_id=run_id,
            target_url=meta.target_url,
            spec_title=meta.spec_title,
            started_at=meta.created_at,
            verdicts=verdicts,
        )
        return {
            "meta": meta,
            "criteria": [
                {
                    "id": c.id,
                    "requirement_id": r.id,
                    "requirement_title": r.title,
                    "statement": c.statement,
                    "priority": c.priority.value,
                }
                for r in (spec.requirements if spec else [])
                for c in r.criteria
            ],
            "verdicts": verdicts,
            "summary": _summary(view),
            "cost": report.cost if report else CostSummary(),
            "notes": report.notes if report else [],
            "out_of_scope": spec.out_of_scope if spec else [],
        }

    @app.post("/api/runs/{run_id}/cancel", status_code=202)
    def cancel_run(run_id: str) -> RunMeta:
        return runs.cancel(run_id)

    # ----- live progress (server-sent events) -----------------------------------------------

    @app.get("/api/runs/{run_id}/events")
    async def run_events(run_id: str, request: Request, after: int = -1) -> StreamingResponse:
        runs.run_dir(run_id)  # 404 before the stream starts
        last = request.headers.get("last-event-id")
        if last and last.lstrip("-").isdigit():
            after = max(after, int(last))

        async def stream() -> AsyncIterator[str]:
            cursor = after
            while True:
                batch = await asyncio.to_thread(runs.wait_events, run_id, cursor, HEARTBEAT_S)
                if await request.is_disconnected():
                    return
                if not batch:
                    yield ": keep-alive\n\n"
                    continue
                for event in batch:
                    cursor = event["id"]
                    yield f"id: {cursor}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"
                    if event["type"] == "end":
                        return

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ----- reports and evidence -------------------------------------------------------------

    @app.get("/api/runs/{run_id}/{name}")
    def report_file(run_id: str, name: str) -> Response:
        media = REPORT_FILES.get(name)
        if media is None:
            raise HTTPException(status_code=404, detail="Unknown report file.")
        path = runs.run_dir(run_id) / name
        if not path.is_file():
            raise HTTPException(status_code=404, detail="The report is not ready yet.")
        headers = {
            "Content-Security-Policy": REPORT_CSP,
            "X-Content-Type-Options": "nosniff",
        }
        return FileResponse(path, media_type=media, headers=headers)

    @app.get("/api/runs/{run_id}/files/{path:path}")
    def evidence(run_id: str, path: str) -> Response:
        media = EVIDENCE_TYPES.get(Path(path).suffix.lower())
        data = RunStore(runs.run_dir(run_id)).read_bytes(path) if media else None
        if media is None or data is None:
            raise HTTPException(status_code=404, detail="No such evidence file.")
        headers = {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
        return Response(data, media_type=media, headers=headers)

    _mount_dashboard(app, settings)
    return app


def _mount_dashboard(app: FastAPI, settings: Settings) -> None:
    dist = Path(settings.web_dist_dir) if settings.web_dist_dir else _default_dist()
    index = dist / "index.html"
    if not index.is_file():

        @app.get("/", include_in_schema=False)
        def not_built() -> HTMLResponse:
            return HTMLResponse(
                "<h1>SpecPilot API</h1><p>The dashboard is not built. Run <code>make web-install "
                "web-build</code> in <code>agent/</code>, or open <a href='/docs'>/docs</a>.</p>"
            )

        return

    @app.get("/{path:path}", include_in_schema=False)
    def dashboard(path: str) -> Response:
        if path.startswith("api/"):
            raise HTTPException(status_code=404)
        target = (dist / path).resolve()
        if path and dist.resolve() in target.parents and target.is_file():
            return FileResponse(target)
        return FileResponse(index)


__all__ = ["RunStatus", "create_app"]
