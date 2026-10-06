from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import types

root = Path('/opt/quant-fabric')
prefix = root/'10_scripts/github_delivery_state_r5'
started = time.monotonic(); outer = started+50
out = {'schema':'quant-fabric/actual-protected-parent-child-section/1',
       'started_at_utc':datetime.now(timezone.utc).isoformat(),'parent_pid':os.getpid(),
       'executable':sys.executable,'namespace_only_fixture_binding':True,
       'receiver_main_or_git_executed':False,'production_adopted':False,
       'provider_worker_calls':0,'fake_signature_or_grant_created':False}
bound = None
try:
    raw = (prefix/'parent_launch.py').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == '2c93fd9493bd350a71d47f93ad6e488b6ad3a7063aaf3d99a50b536e5d7e8bc5'
    module = types.ModuleType('qualification_parent_entry');module.__file__=str(prefix/'parent_launch.py')
    exec(compile(raw,module.__file__,'exec'),module.__dict__)
    bound,receiver,cfg = module.prepare(root,'9951f42495abce0e9a89db5312a5647f7b2c75a085d7a14fbdffd7ae7c45113b',outer)
    out['actual_parent_prepare'] = True
    v = bound.modules['runtime_visibility.py']; gateway = bound.modules['state_gateway.py']
    reader = bound.modules['reader_process.py']; consumer = bound.modules['state_consumer.py']
    # The section reuses an actual monotonic deadline; Git/observer are NOT invoked.
    budget = gateway.SharedBudget(types.SimpleNamespace(deadline=min(started+45,outer-2),private_group=True))
    now = datetime.now(timezone.utc).isoformat()
    doc = {'schema':consumer.QUERY_SCHEMA,'target':consumer.TARGET,'audience':consumer.AUDIENCE,
           'request':{'schema':v.REQUEST_SCHEMA,'operation':v.OPERATION,'mission':v.MISSION,
                      'request_id':'onsite-protected-reader-r7-20261006',
                      'issued_at':now,'task_ids':['dot-hub-unattended-custody-20261006-r2']}}
    response = reader.run(cfg['readonly_state'],doc,bounded_runner=receiver.bounded_process,
                          launch=cfg['readonly_launch'],budget=budget,parent_guard=bound)
    consumer.validate_response(doc,response,datetime.now(timezone.utc).isoformat())
    bound.assert_intact()
    out['typed_response'] = response
    out['status'] = 'ACTUAL_BOUND_PARENT_AND_PROTECTED_CHILD_SECTION_PASS'
    out['scope_excludes'] = ['full observer.main/receiver.run/Git feedback/45s50s real whole chain',
                             'production installation or acceptance','financial or research admission']
except Exception as error:
    out['status'] = 'SECTION_QUALIFICATION_FAILED_KEEP_PRODUCTION'
    out['error_class'] = type(error).__name__
    out['reason'] = str(error) if isinstance(error,(ValueError,AssertionError)) else 'CONTROLLED_QUALIFICATION_ERROR'
finally:
    if bound is not None:bound.close()
    out['elapsed_seconds'] = time.monotonic()-started
    out['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(out,sort_keys=True))
sys.exit(0 if out['status'].endswith('SECTION_PASS') else 2)
