"""On-disk layout of one audit run (everything is plain JSON, easy to inspect and serve).

<run_dir>/
  spec.json  plan.json  run.json
  verdicts/<criterion_id>.json     # written as each criterion finishes (enables --resume)
  <criterion_id>-sN/ steps.jsonl result.json step-NNN.jpg   # evidence per scenario
  report.json  report.md  report.html
"""

from __future__ import annotations

from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from specpilot.schemas import AuditPlan, CriterionVerdict, ParsedSpec, RunReport
from specpilot.security import redact

M = TypeVar("M", bound=BaseModel)


def safe_name(criterion_id: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in criterion_id)


class RunStore:
    def __init__(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        (run_dir / "verdicts").mkdir(parents=True, exist_ok=True)

    def _write(self, name: str, model: BaseModel, *, mask: bool = False) -> Path:
        path = self.run_dir / name
        tmp = path.with_suffix(path.suffix + ".tmp")
        text = model.model_dump_json(indent=2)
        tmp.write_text(redact(text) if mask else text, encoding="utf-8")
        tmp.replace(path)  # atomic: a crash never leaves a half-written file
        return path

    def _read(self, name: str, schema: type[M]) -> M | None:
        path = self.run_dir / name
        if not path.exists():
            return None
        try:
            return schema.model_validate_json(path.read_text(encoding="utf-8"))
        except ValueError:
            return None

    def save_spec(self, spec: ParsedSpec) -> None:
        self._write("spec.json", spec)

    def load_spec(self) -> ParsedSpec | None:
        return self._read("spec.json", ParsedSpec)

    def save_plan(self, plan: AuditPlan) -> None:
        self._write("plan.json", plan)

    def load_plan(self) -> AuditPlan | None:
        return self._read("plan.json", AuditPlan)

    def save_verdict(self, verdict: CriterionVerdict) -> None:
        self._write(f"verdicts/{safe_name(verdict.criterion_id)}.json", verdict, mask=True)

    def load_verdict(self, criterion_id: str) -> CriterionVerdict | None:
        return self._read(f"verdicts/{safe_name(criterion_id)}.json", CriterionVerdict)

    def save_report(self, report: RunReport) -> None:
        self._write("report.json", report, mask=True)

    def load_report(self) -> RunReport | None:
        return self._read("report.json", RunReport)

    def read_bytes(self, relative: str) -> bytes | None:
        path = (self.run_dir / relative).resolve()
        if self.run_dir.resolve() not in path.parents or not path.is_file():
            return None
        return path.read_bytes()
