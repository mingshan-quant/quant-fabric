#!/usr/bin/env python3
import hashlib
import os
import py_compile
import shutil
import stat
import sys
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
STAGING = ROOT / "08_backups/codex_data_continuity_gate_20260715T070700Z/staging"
SCRIPTS = ROOT / "10_scripts"

FILES = {
    "strategy_family_candidate_engine.py": "82a932fed6c98d585f403f92e0001be7da4864b679c481f2862d8a7913dbd377",
    "evidence_index_bnb_min_backtest_absorber.py": "ef0a00f1a927f89b17c67d228572e78bfd833377a7d43537f7a8f47713eff58e",
    "daily_report_v6.py": "f886b750b94007359a7d3769f9a855229d33e9f5349210a44ab01b2936effcd0",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    prepared = []
    for name, expected in FILES.items():
        source = STAGING / name
        target = SCRIPTS / name
        actual = sha256(target)
        if actual != expected:
            raise RuntimeError(f"preimage hash drift: {target} expected={expected} actual={actual}")
        py_compile.compile(str(source), doraise=True)
        mode = stat.S_IMODE(target.stat().st_mode)
        temp = target.with_name(f".{target.name}.codex-data-continuity-{os.getpid()}.tmp")
        shutil.copyfile(source, temp)
        os.chmod(temp, mode)
        prepared.append((source, target, temp))

    try:
        for _, target, temp in prepared:
            os.replace(temp, target)
            print(f"APPLIED {target} {sha256(target)}")
    finally:
        for _, _, temp in prepared:
            temp.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
