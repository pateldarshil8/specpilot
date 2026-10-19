"""Runs audits in background threads and keeps their live event streams.

Each run lives in ``<data_dir>/runs/<run_id>/``. Besides the files the audit itself writes
(see :mod:`specpilot.audit.store`) the manager adds:

    run.json       status and settings of the run
    prd.txt        the PRD text that was submitted
    events.jsonl   every progress event, so a finished run can be replayed after a restart
"""

from __future__ import annotations

import json
import re
import secrets
import threading
from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from specpilot import llm as llm_pkg
from specpilot.audit import AuditRunner
from specpilot.config import Settings
from specpilot.llm import LLMClient
from specpilot.report.render import write_all
from specpilot.schemas import utcnow
from specpilot.security import redact, redact_obj

RUN_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")
Event = dict[str, Any]
LLMFactory = Callable[[Settings], LLMClient]


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def finished(self) -> bool:
        return self in (RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED)


class RunOptions(BaseModel):
    only: list[str] | None = None
    limit: int | None = Field(default=None, ge=1, le=500)
    replay: bool = True
    max_cost_usd: float | None = Field(default=None, gt=0, le=1000)


class RunMeta(BaseModel):
    id: str
    target_url: str
    status: RunStatus = RunStatus.QUEUED
    created_at: datetime = Field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    spec_title: str = ""
    criteria_total: int = 0
    error: str | None = None
    options: RunOptions = Field(default_factory=RunOptions)


class RunNotFound(KeyError):
    pass


class InvalidRun(ValueError):
    pass


def validate_target(url: str) -> str:
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or len(url) > 2048:
        raise InvalidRun("The target must be a full http:// or https:// URL.")
    return url


class _Live:
    """In-memory state of one run: its events and a condition to wait for new ones."""

    def __init__(self, meta: RunMeta, run_dir: Path) -> None:
        self.meta = meta
        self.run_dir = run_dir
        self.events: list[Event] = []
        self.cond = threading.Condition()
        self.cancel = threading.Event()
        self.thread: threading.Thread | None = None


class RunManager:
    def __init__(
        self,
        settings: Settings,
        llm_factory: LLMFactory | None = None,
        runs_dir: Path | None = None,
    ) -> None:
        self.settings = settings
        self.llm_factory: LLMFactory = llm_factory or (lambda s: llm_pkg.create_llm(s))
        self.runs_dir = runs_dir or Path(settings.data_dir) / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._live: dict[str, _Live] = {}
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(max(1, settings.web_max_concurrent_runs))

    # ----- lookup ---------------------------------------------------------------------------

    def run_dir(self, run_id: str) -> Path:
        if not RUN_ID.match(run_id):
            raise RunNotFound(run_id)
        path = self.runs_dir / run_id
        if not path.is_dir():
            raise RunNotFound(run_id)
        return path

    def get(self, run_id: str) -> RunMeta:
        with self._lock:
            live = self._live.get(run_id)
        if live:
            return live.meta.model_copy(deep=True)
        return self._load_meta(self.run_dir(run_id))

    def list_runs(self) -> list[RunMeta]:
        metas: list[RunMeta] = []
        for path in self.runs_dir.iterdir():
            if path.is_dir() and RUN_ID.match(path.name):
                try:
                    metas.append(self.get(path.name))
                except (RunNotFound, ValueError):
                    continue
        return sorted(metas, key=lambda m: m.created_at, reverse=True)

    def _load_meta(self, run_dir: Path) -> RunMeta:
        meta = RunMeta.model_validate_json((run_dir / "run.json").read_text(encoding="utf-8"))
        if not meta.status.finished:  # the server stopped while this run was in flight
            meta.status = RunStatus.FAILED
            meta.error = meta.error or "The server stopped before this run finished."
        return meta

    def _save_meta(self, live: _Live) -> None:
        path = live.run_dir / "run.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(live.meta.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(path)

    # ----- starting and stopping ------------------------------------------------------------

    def create(self, url: str, prd: str, options: RunOptions | None = None) -> RunMeta:
        url = validate_target(url)
        prd = prd.strip()
        if not prd:
            raise InvalidRun("The PRD is empty.")
        if len(prd) > self.settings.web_max_prd_chars:
            raise InvalidRun(
                f"The PRD is longer than {self.settings.web_max_prd_chars} characters."
            )
        run_id = f"{utcnow():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        run_dir = self.runs_dir / run_id
        run_dir.mkdir(parents=True)
        (run_dir / "prd.txt").write_text(prd, encoding="utf-8")
        live = _Live(RunMeta(id=run_id, target_url=url, options=options or RunOptions()), run_dir)
        self._save_meta(live)
        with self._lock:
            self._live[run_id] = live
        live.thread = threading.Thread(
            target=self._execute, args=(live, prd), name=f"run-{run_id}", daemon=True
        )
        live.thread.start()
        return live.meta.model_copy(deep=True)

    def cancel(self, run_id: str) -> RunMeta:
        with self._lock:
            live = self._live.get(run_id)
        if live is None:
            meta = self.get(run_id)  # raises RunNotFound for unknown ids
            return meta  # already finished (or from a previous server process)
        if not live.meta.status.finished:
            live.cancel.set()
            self._publish(live, {"type": "cancel_requested"})
        return live.meta.model_copy(deep=True)

    # ----- events ---------------------------------------------------------------------------

    def _publish(self, live: _Live, event: Event) -> None:
        with live.cond:
            event = {"id": len(live.events), "ts": utcnow().isoformat(), **redact_obj(event)}
            live.events.append(event)
            with (live.run_dir / "events.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, default=str) + "\n")
            live.cond.notify_all()

    def events_after(self, run_id: str, after: int = -1) -> list[Event]:
        """Events with an id greater than ``after`` (all of them when ``after`` is -1)."""
        with self._lock:
            live = self._live.get(run_id)
        if live:
            with live.cond:
                return live.events[after + 1 :]
        path = self.run_dir(run_id) / "events.jsonl"
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines[after + 1 :] if line.strip()]

    def wait_events(self, run_id: str, after: int, timeout: float) -> list[Event]:
        """Like :meth:`events_after` but blocks up to ``timeout`` seconds for a new event."""
        with self._lock:
            live = self._live.get(run_id)
        if live is None:
            return self.events_after(run_id, after)
        with live.cond:
            ended = bool(live.events) and live.events[-1].get("type") == "end"
            if len(live.events) <= after + 1 and not ended:
                live.cond.wait(timeout)
            return live.events[after + 1 :]

    # ----- the background job ---------------------------------------------------------------

    def _execute(self, live: _Live, prd: str) -> None:
        meta = live.meta
        try:
            if not self._wait_for_slot(live):
                self._finish(live, RunStatus.CANCELLED)
                return
            try:
                self._run_audit(live, prd)
            finally:
                self._slots.release()
        except Exception as exc:  # noqa: BLE001 - report any failure instead of dying silently
            meta.error = redact(f"{type(exc).__name__}: {exc}")[:500]
            self._publish(live, {"type": "error", "message": meta.error})
            self._finish(live, RunStatus.FAILED)

    def _wait_for_slot(self, live: _Live) -> bool:
        self._publish(live, {"type": "queued"})
        while not self._slots.acquire(timeout=0.5):
            if live.cancel.is_set():
                return False
        if live.cancel.is_set():
            self._slots.release()
            return False
        return True

    def _run_audit(self, live: _Live, prd: str) -> None:
        from specpilot.spec.loader import load_spec_text

        meta = live.meta
        opts = meta.options
        settings = self.settings.model_copy(update={"replay_failures": opts.replay})
        if opts.max_cost_usd is not None:
            settings.max_cost_usd = opts.max_cost_usd
        meta.status = RunStatus.RUNNING
        meta.started_at = utcnow()
        self._save_meta(live)
        self._publish(live, {"type": "status", "status": meta.status.value})

        client = self.llm_factory(settings)
        self._publish(live, {"type": "parsing"})
        spec = load_spec_text(prd, client, settings, json_ok=True)
        meta.spec_title = spec.title
        meta.criteria_total = len(spec.all_criteria())
        self._save_meta(live)

        runner = AuditRunner(
            settings,
            client,
            live.run_dir,
            meta.target_url,
            on_event=lambda e: self._publish(live, e),
            should_stop=live.cancel.is_set,
        )
        report = runner.run(spec, only=opts.only, limit=opts.limit)
        write_all(report, live.run_dir)
        self._finish(live, RunStatus.CANCELLED if live.cancel.is_set() else RunStatus.COMPLETED)

    def _finish(self, live: _Live, status: RunStatus) -> None:
        live.meta.status = status
        live.meta.finished_at = utcnow()
        self._save_meta(live)
        self._publish(live, {"type": "end", "status": status.value})
