#!/usr/bin/env python3
"""Existing daily entry; report generation belongs to operating_report."""
from __future__ import annotations
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
sys.path.insert(0, str(ROOT / "10_scripts"))


def generate(output: Path, drilldown: Path) -> None:
    from operating_report import generate as generate_operating
    return generate_operating(ROOT, output=output)


def main() -> int:
    from operating_report import main as operating_main
    return operating_main()


if __name__ == "__main__":
    raise SystemExit(main())
