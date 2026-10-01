"""Close the read-only audit with exact source pins and two registry metadata rows."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import socket
import urllib.request

ROOT = Path('/opt/quant-fabric')
MISSION = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'


def main():
    identity = {'hostname': socket.gethostname()}
    for key in ('instance-id', 'region-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+key, timeout=5) as response:
            identity[key] = response.read().decode().strip()
    assert identity == {'hostname': 'cloud-hub-01', 'instance-id': 'i-j6c5p1lit9c8w4oq4wlr',
                        'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}
    out = {'registry_role': 'HISTORICAL_ATTACHMENT', 'identity': identity,
           'observed_at': datetime.now(timezone.utc).isoformat(), 'source_pins': {}}
    for path in [MISSION/'closure_R2_manifest.json', MISSION/'r3/operating_delivery_manifest.json',
                 ROOT/'04_reports/r2r3_accept_health_20260910.json',
                 ROOT/'10_scripts/operating_report.py', ROOT/'10_scripts/reporting_snapshot.py',
                 ROOT/'10_scripts/daily_report.sh', ROOT/'10_scripts/daily_report_v6.py',
                 ROOT/'09_configs/hermes/scripts/daily_report_deliver_existing.sh']:
        out['source_pins'][str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    path = ROOT/'14_ledgers/canonical_delivery_registry_state.json'
    data = path.read_bytes()
    state = json.loads(data)
    wanted = {'a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd',
              '4afded678f8adebcd1586e79d679118cb3f2e5f1795a4656eb5c1ba02c05be0f'}
    rows = [{key: row.get(key) for key in ('delivery_identity', 'manifest_sha256', 'status',
                                          'canonical_accepted', 'acceptance_evidence_sha256',
                                          'acceptance_evidence_path', 'accepted_at', 'registry_role')}
            for row in state.get('deliveries', []) if row.get('delivery_identity') in wanted]
    out['registry_projection'] = {'source_path': str(path), 'source_sha256': hashlib.sha256(data).hexdigest(),
                                   'source_generated_at': state.get('generated_at'), 'rows': rows,
                                   'scope': 'EXACT_IDENTITIES_METADATA_ONLY_NOT_FORMAL_VERDICT_OR_FULL_ACCEPTANCE_LEDGER_SEARCH'}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == '__main__':
    main()
