"""Evidence on disk: ``<run_dir>/<criterion_id>/{steps.jsonl,result.json,step-NNN.jpg}``."""

from __future__ import annotations

from pathlib import Path

from specpilot.schemas import ExecutionResult, StepRecord


class EvidenceWriter:
    def __init__(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        run_dir.mkdir(parents=True, exist_ok=True)

    def _dir(self, criterion_id: str) -> Path:
        path = self.run_dir / criterion_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def write_step(self, criterion_id: str, record: StepRecord) -> None:
        with (self._dir(criterion_id) / "steps.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(record.model_dump_json() + "\n")

    def write_result(self, result: ExecutionResult) -> Path:
        path = self._dir(result.criterion_id) / "result.json"
        path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return path

    def read_result(self, criterion_id: str) -> ExecutionResult:
        path = self.run_dir / criterion_id / "result.json"
        return ExecutionResult.model_validate_json(path.read_text(encoding="utf-8"))
