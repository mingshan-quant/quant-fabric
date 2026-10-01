#!/usr/bin/env python3
"""Strict active-root pointer reader shared by V8 control-plane consumers."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


DEFAULT_ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_active_root(root: Path = DEFAULT_ROOT) -> dict:
    root = Path(root).resolve()
    root_seed = (root / "00_root_seed").resolve()
    pointer_path = root_seed / "current_root_package.json"
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    if not isinstance(pointer, dict):
        raise ValueError("active_root_pointer_not_object")
    raw_path = str(pointer.get("path") or "").strip()
    if not raw_path:
        raise ValueError("active_root_path_missing")
    active_path = Path(raw_path).resolve()
    if active_path.parent != root_seed:
        raise ValueError(f"active_root_path_outside_root_seed:{active_path}")
    if not active_path.is_file():
        raise ValueError(f"active_root_missing:{active_path}")
    actual_sha256 = sha256_file(active_path)
    expected_sha256 = str(pointer.get("sha256") or "").strip().lower()
    if not expected_sha256:
        raise ValueError("active_root_sha256_missing")
    if actual_sha256 != expected_sha256:
        raise ValueError(
            f"active_root_sha256_mismatch:expected={expected_sha256}:actual={actual_sha256}"
        )
    return {
        "pointer_path": str(pointer_path),
        "pointer_sha256": sha256_file(pointer_path),
        "path": str(active_path),
        "sha256": actual_sha256,
        "version": (
            pointer.get("current_root_package_version")
            or pointer.get("version")
            or "UNKNOWN"
        ),
        "revision": (
            pointer.get("review_revision")
            or pointer.get("revision")
            or pointer.get("current_revision")
            or "UNKNOWN"
        ),
        "status": pointer.get("status"),
        "canonical_finalization_status": pointer.get("canonical_finalization_status"),
        "pointer": pointer,
    }
