"""Benchmark apps: small web apps with matching PRDs, each in a clean and a buggy version.

Every app lives in its own folder with:

* ``server.py``: ``build(buggy)`` returns the pages to serve; defects sit behind ``# DEFECT Dn``
* ``PRD.md``: the requirements, written for people
* ``spec.json``: the same requirements as frozen, numbered criteria (so scoring never depends on
  how the PRD parser happened to split them on a given run)
* ``labels.json``: ground truth, mapping each planted defect to the criteria it breaks
* ``oracle.py``: deterministic browser checks that prove the labels are right, with no model
"""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType

APPS_DIR = Path(__file__).parent


def app_names() -> list[str]:
    """Every app folder that has labels, in a stable order."""
    return sorted(p.parent.name for p in APPS_DIR.glob("*/labels.json"))


def load_module(app: str, name: str) -> ModuleType:
    return importlib.import_module(f"evals.apps.{app}.{name}")
