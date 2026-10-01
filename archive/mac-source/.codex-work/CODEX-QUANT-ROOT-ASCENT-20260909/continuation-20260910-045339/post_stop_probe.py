"""Read-only containment verification, not an acceptance or a denied-command retry."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

D = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
H = D / 'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest() == '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0, str(H.parent))
from deploy_api_pin_guard import host_identity

out = {'observed_at': datetime.now(timezone.utc).isoformat(), 'host': host_identity(),
       'read_only': True, 'independent_acceptance': False}
out['temporary_review_process_present'] = {str(pid): (Path('/proc') / str(pid)).exists()
                                           for pid in (485421, 486534)}
p = subprocess.run(['systemctl', 'list-units', '--all', '--type=service', '--no-legend', '--plain'],
                   capture_output=True, text=True, timeout=10)
out['project_service_rows'] = [s for s in p.stdout.splitlines()
                               if any(t in s.lower() for t in ('quant', 'hermes', 'cloud-hub'))]
out['service_probe_exit_code'] = p.returncode
home = Path('/opt/quant-fabric/09_configs/hermes')
with sqlite3.connect((home / 'state.db').as_uri() + '?mode=ro', uri=True) as c:
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA query_only=ON')
    out['review_sessions'] = [dict(r) for r in c.execute(
        'SELECT id, source, model, started_at, ended_at FROM sessions WHERE id IN (?,?)',
        ('20260910_131257_843af4', '20260910_131759_45f9ff'))]
    out['review_message_types'] = [dict(r) for r in c.execute(
        'SELECT role, tool_name, count(*) AS count FROM messages WHERE session_id=? GROUP BY role, tool_name',
        ('20260910_131759_45f9ff',))]
state = json.loads(Path('/opt/quant-fabric/14_ledgers/canonical_delivery_registry_state.json').read_bytes())
identities = {'a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd',
              '4afded678f8adebcd1586e79d679118cb3f2e5f1795a4656eb5c1ba02c05be0f'}
keys = ('delivery_identity', 'manifest_sha256', 'status', 'canonical_accepted',
        'acceptance_evidence_path', 'acceptance_evidence_sha256')
out['current_registry'] = [{k: r.get(k) for k in keys} for r in state.get('deliveries', [])
                            if r.get('delivery_identity') in identities]
ret = D / 'continuation-20260910-045339/hermes-independent/RETURN.json'
out['hermes_return'] = {'path': str(ret), 'exists': ret.exists()}
if ret.is_file():
    raw = ret.read_bytes()
    out['hermes_return'].update(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
print(json.dumps(out, ensure_ascii=False, indent=2))
