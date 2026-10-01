"""Freeze test-only handoff; every write stays next to this script."""
import datetime
import hashlib
import json
from pathlib import Path
B=Path(__file__).resolve().parent
C=B.parent
M=C.parents[1]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
inputs=[C/'worker-proposal-parity/revision122/candidate/deepseek_harness_canary.py',
        C/'worker123-diagnostic/deepseek_harness_canary.py',
        C/'worker123-diagnostic/local_worker_client.py',
        C/'chain-evidence/20260919T210823126581Z.json',
        M/'research-operating-20260913/routing115/test_identity.py',
        M/'research-operating-20260913/routing115/test_literal.py',
        M/'research-operating-20260913/routing115/INTEGRATION.md']
value={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
       'classification':'BUILDER_TEST_ONLY_NOT_INDEPENDENT_ACCEPTANCE',
       'status':'DIAGNOSTIC_DELTA_TESTED_THREE_TRANSPORT_CLOSURE_GAPS_REPRODUCED',
       'inputs':{str(p):sha(p) for p in inputs},
       'files':{p.name:sha(p) for p in sorted(B.glob('*')) if p.is_file() and p.name!='MANIFEST.json'},
       'writes_outside_scope':0,'paid_model_calls':0,'production_actions':0,
       'live_wrapper_content':'UNKNOWN_NOT_RECONSTRUCTED'}
with (B/'MANIFEST.json').open('x') as f:json.dump(value,f,indent=2)
print(json.dumps({'manifest_sha256':sha(B/'MANIFEST.json'),'diagnostic123_helper_sha256':sha(inputs[1]),
                  'tests_sha256':sha(B/'test-results.json')}))
