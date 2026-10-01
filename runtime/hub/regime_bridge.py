#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""Regime bridge — reads regime_detector stdout, writes to regime_playbook.jsonl."""
import subprocess, json, os
from datetime import datetime, timezone

PYTHON311 = '/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11'
DETECTOR = '/opt/quant-fabric/09_configs/hermes/scripts/regime_detector.py'
PLAYBOOK = '/opt/quant-fabric/14_ledgers/regime_playbook.jsonl'

def parse_regime(stdout):
    """Parse detector output like: regime=TREND_DOWN bias=BULLISH confidence=LOW_MEDIUM"""
    result = {}
    for part in stdout.strip().split():
        if '=' in part:
            k, v = part.split('=', 1)
            result[k.strip()] = v.strip()
    return result

try:
    # Run detector with correct Python
    p = subprocess.Popen([PYTHON311, DETECTOR], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = p.communicate(timeout=15)
    stdout = out.decode('utf-8') if out else ''
    stderr = err.decode('utf-8') if err else ''
    if p.returncode != 0:
        print('REGIME_BRIDGE_ERROR: detector failed: ' + stderr[:200])
        exit(1)
    
    regime_data = parse_regime(stdout)
    if not regime_data:
        print('REGIME_BRIDGE_ERROR: could not parse output: ' + stdout[:200])
        exit(1)
    
    # Build playbook entry
    entry = {
        'event': 'regime_playbook_update',
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'source': 'regime_bridge_v1',
        'regime': regime_data.get('regime', 'UNKNOWN'),
        'bias': regime_data.get('bias', 'UNKNOWN'),
        'confidence': regime_data.get('confidence', 'UNKNOWN'),
        'detector_raw': stdout.strip(),
    }
    
    # Append to playbook
    with open(PLAYBOOK, 'a') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')
    
    print(f'REGIME_BRIDGE: {regime_data.get("regime")} bias={regime_data.get("bias")} conf={regime_data.get("confidence")}')

except Exception as e:
    print(f'REGIME_BRIDGE_ERROR: {e}')
    exit(1)
