#!/usr/bin/env python3
"""Invoke Hermes' official SQLite-safe runtime repair against one staged tree."""

import json
from dataclasses import asdict
from pathlib import Path

from hermes_cli.managed_uv import repair_vulnerable_runtime


PROJECT = Path("/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.4-20260818T143500Z")
result = repair_vulnerable_runtime(
    "/root/.local/bin/uv",
    project_root=PROJECT,
    venv_dir=PROJECT / "venv",
)
print(json.dumps(asdict(result), ensure_ascii=False, sort_keys=True))
