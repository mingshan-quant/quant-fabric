"""Single active worker topology for the cloud-hub control plane."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


DEFAULT_POLICY_PATH = Path("/opt/quant-fabric/09_configs/quant_fabric_topology_v1.json")
DEFAULT_ACTIVE = ("local-01",)


def load_topology(root: Path | str = "/opt/quant-fabric") -> dict[str, Any]:
    path = Path(root) / "09_configs" / "quant_fabric_topology_v1.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, TypeError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    active = value.get("active_worker_nodes")
    retired = value.get("retired_worker_nodes")
    if not isinstance(active, list) or not all(isinstance(item, str) for item in active):
        active = list(DEFAULT_ACTIVE)
    if not isinstance(retired, list) or not all(isinstance(item, str) for item in retired):
        retired = ["local-02"]
    value["active_worker_nodes"] = list(dict.fromkeys(active))
    value["retired_worker_nodes"] = [item for item in dict.fromkeys(retired) if item not in active]
    value.setdefault("schema_version", "quant_fabric_topology_v1")
    value.setdefault("canonical_owner", "cloud-hub-01 / Hermes")
    return value


def active_worker_nodes(root: Path | str = "/opt/quant-fabric") -> tuple[str, ...]:
    return tuple(load_topology(root)["active_worker_nodes"])


def retired_worker_nodes(root: Path | str = "/opt/quant-fabric") -> tuple[str, ...]:
    return tuple(load_topology(root)["retired_worker_nodes"])
