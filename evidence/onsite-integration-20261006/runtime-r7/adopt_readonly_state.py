import contextlib
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import types

HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
out = {'schema':'quant-fabric/readonly-state-builder-adoption/1',
       'started_at_utc':datetime.now(timezone.utc).isoformat(),
       'authority_scope':'Owner current ordinary integration; no financial/Root promotion permission',
       'independent_technical_review':'fixed R7 affected-tooling GO; not Hermes signature',
       'financial_admission':'HELD','provider_worker_calls':0,
       'research_gates_modified':False,'formal_acceptance':False}
try:
    ns = {'__file__':str(HERE/'qualify_construct_r7.py'),'__name__':'adoption_construction_only'}
    with contextlib.redirect_stdout(io.StringIO()):
        try:exec(compile((HERE/'qualify_construct_r7.py').read_bytes(),ns['__file__'],'exec'),ns)
        except SystemExit as code:assert code.code == 0
    assert ns['result']['status'].endswith('PASS_NOT_ADOPTED')
    raw = (HERE/'candidate/state_transaction.py').read_bytes()
    manifest = json.loads((HERE/'delivery-manifest.json').read_bytes())
    expected = next(x['sha256'] for x in manifest['files'] if x['path'].endswith('/state_transaction.py'))
    assert hashlib.sha256(raw).hexdigest() == expected
    module = types.ModuleType('fixed_r7_state_transaction');module.__file__=str(HERE/'candidate/state_transaction.py')
    exec(compile(raw,module.__file__,'exec'),module.__dict__)
    original = HERE.parent/'runtime-r6/original-helpers'
    atomic,locks = module.modules(original/'installer.py',original/'adopt_r2.py')
    out['result'] = module.install(ROOT,ns['images'],ns['image_pins'],atomic,locks,
                                   outer=Path('/run/lock/quant-fabric-canonical-control-cycle.lock'))
    out['status'] = 'READONLY_STATE_DEPLOYED_PENDING_LIVE_PROOF_AND_FORMAL_ACCEPTANCE'
except Exception as error:
    out['status'] = 'ADOPTION_HELD_NO_BLIND_RETRY'
    out['error_class'] = type(error).__name__
    out['reason'] = str(error) if isinstance(error,(ValueError,AssertionError)) else 'CONTROLLED_IO_FAILURE'
finally:
    out['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
    path = HERE/'ACTUAL_ADOPTION_RESULT.json'
    path.write_text(json.dumps(out,sort_keys=True,indent=2)+'\n')
    print(json.dumps(out,sort_keys=True))
sys.exit(0 if out['status'].startswith('READONLY_STATE_DEPLOYED') else 2)
