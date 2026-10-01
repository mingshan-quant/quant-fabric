"""CAS one diagnostic receiver, retaining exact rollback and behavioral proof."""
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/claim-no-result-20260911'
sys.path.insert(0,str(D.parent))
from deploy_api_pin_guard import host_identity,deployment_lock,metadata,install,sha,services,health,restart,ready_health
from build_frozen_program import freeze
old_sha='269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'
new_sha='a47822c721418a62cb51fe59b312a472466feb1c4b34398a84b49ec5645cb3ac'
live=R/'06_services/cloud-hub-api/main.py'
host=host_identity()
with deployment_lock():
    before=live.read_bytes();new=(D/'main.py').read_bytes()
    assert sha(before)==old_sha and sha(new)==new_sha
    assert (D/'main.preimage.py').read_bytes()==before
    test=subprocess.run([sys.executable,'-B',str(D/'test_health_observation.py')],capture_output=True,text=True,timeout=20)
    freeze(D/'observation-tests.json',{'returncode':test.returncode,'stdout':test.stdout,'stderr':test.stderr,'scope':'five extracted API behavior tests including original model recovery and unchanged other AST'})
    assert test.returncode==0
    baseline={'host':host,'services':services(),'health':health(),'preimage_sha256':old_sha,'candidate_sha256':new_sha,'at':datetime.now(timezone.utc).isoformat()}
    freeze(D/'observation-preimage.json',baseline)
    info=metadata(live)
    try:
        install(live,new,info,expected_sha256=old_sha)
        restart()
        smoke=ready_health()
    except BaseException:
        install(live,before,info,expected_sha256=new_sha)
        restart()
        freeze(D/'observation-rollback.json',{'health':ready_health(),'restored_sha256':sha(live.read_bytes())})
        raise
    freeze(D/'observation-deployment.json',{'host':host,'after_sha256':sha(live.read_bytes()),'services':services(),'health':smoke,'at':datetime.now(timezone.utc).isoformat(),'independent_acceptance':False,'worker_changed':False,'hermes_restarted':False})
print('DIAGNOSTIC_RECEIVER_DEPLOYED_NO_WORKER_OR_HERMES_CHANGE')
