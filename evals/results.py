"""Saving, loading and fingerprinting benchmark results."""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Any

from evals.scoring import CriterionResult, RunResult

SCHEMA_VERSION = 1
REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = Path(__file__).resolve().parent / "results"

# Everything that tells the model what to do. If none of these change, a held-out rerun would only
# measure luck.
PROMPT_FILES = (
    "agent/specpilot/agent/prompts.py",
    "agent/specpilot/plan/prompts.py",
    "agent/specpilot/spec/prompts.py",
    "agent/specpilot/verify/prompts.py",
)


def prompt_hash(root: Path = REPO_ROOT) -> str:
    digest = hashlib.sha256()
    for rel in PROMPT_FILES:
        digest.update(rel.encode())
        digest.update((root / rel).read_bytes())
    return digest.hexdigest()[:16]


def code_version(root: Path = REPO_ROOT) -> str:
    """Short git commit of the code under test, with ``+uncommitted`` if the tree has changes."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return f"{sha}+uncommitted" if dirty else sha


def run_to_dict(run: RunResult) -> dict[str, Any]:
    return asdict(run)


def run_from_dict(data: dict[str, Any]) -> RunResult:
    return RunResult(
        app=data["app"],
        version=data["version"],
        trial=int(data["trial"]),
        criteria=[CriterionResult(**c) for c in data.get("criteria", [])],
        cost_usd=data.get("cost_usd"),
        duration_s=float(data.get("duration_s", 0.0)),
        error=data.get("error", ""),
    )


def load_results(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA_VERSION:
        raise ValueError(f"{path.name}: unsupported results schema {data.get('schema')!r}")
    return data


def held_out_hashes(results_dir: Path = RESULTS_DIR) -> dict[str, str]:
    """Prompt hash -> results file, for every earlier REAL run of a held-out app."""
    seen: dict[str, str] = {}
    for path in sorted(results_dir.glob("*.json")):
        try:
            data = load_results(path)
        except (OSError, ValueError):
            continue
        if data.get("mode") == "real" and data.get("held_out"):
            seen.setdefault(str(data.get("prompt_hash")), path.name)
    return seen
