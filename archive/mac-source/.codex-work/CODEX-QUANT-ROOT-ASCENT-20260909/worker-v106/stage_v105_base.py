"""Copy the immutable published v105 base into this private staging directory."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parent / 'worker-v105'
PINS = {
    'local_worker_client.py': '1eeb1bffc664e5af6b0c8a9db30eb61e56e9808f94268e1532b3ee6f874fae30',
    'local-worker-client_windows_v1_v105.zip': '4137f6f4e2526b2b321643678d429cca9f28b4348c7a527b48e305cc2b584c7f',
    'qf_original_export_recovery.py': '2f7dbd226f288b9834a14135e5659b03397fc5b91eb07ebc8a71782f7b59b2c6',
    'qf_original_export_audit.py': '2f967d1298854ca3d62ba91a9027bb91cc93b8ef3be13306fe19ed0411bbb3be',
    'qf_research_cashflow.py': '9b33a43e351e6c1674eb9da58e8cf50de32d496cd8d0ad47d1a3d2e17251bd6e',
}
for name, expected in PINS.items():
    assert hashlib.sha256((OLD / name).read_bytes()).hexdigest() == expected, name
for name in ('local_worker_client.py', 'qf_original_export_recovery.py',
             'qf_original_export_audit.py', 'qf_research_cashflow.py'):
    with (ROOT / name).open('xb') as stream:
        stream.write((OLD / name).read_bytes())
with (ROOT / 'BASE_PINS.json').open('x') as stream:
    json.dump(PINS, stream, indent=2)
    stream.write('\n')
print('v105 exact base staged; published files unchanged')
