#!/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
"""
CFB-023 backfill: Manually trigger daily_evolution_organ.py to backfill
evolution ledgers for 2026-06-29 and 2026-06-30.

Run this once, then daily_report.sh Section 9 will auto-maintain.
"""
import subprocess, sys

ROOT = '/opt/quant-fabric'
SCRIPT = f'{ROOT}/10_scripts/daily_evolution_organ.py'
PY = '/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11'

print(f"[CFB-023] Running daily_evolution_organ.py to backfill evolution ledgers...")
result = subprocess.run(
    [PY, SCRIPT],
    capture_output=True, text=True, timeout=120, cwd=ROOT
)
if result.returncode == 0:
    print(f"[CFB-023] SUCCESS: evolution ledgers updated")
    print(result.stdout[:500])
else:
    print(f"[CFB-023] FAILED (exit {result.returncode}):")
    print(result.stderr[:500])
    sys.exit(1)
