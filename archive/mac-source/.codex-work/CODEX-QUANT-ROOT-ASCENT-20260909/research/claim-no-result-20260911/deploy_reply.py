"""CAS replay repair; restart only the existing API pair, never Hermes."""
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/claim-no-result-20260911'
sys.path.insert(0,str(D.parent))
from deploy_api_pin_guard import host_identity,deployment_lock,metadata,install,sha,services,health,restart,ready_health
from build_frozen_program import freeze
old_sha='a47822c721418a62cb51fe59b312a472466feb1c4b34398a84b49ec5645cb3ac'
new_sha='820fcafae937d3388465a42e9360d615cb597d8906a504b6ba658cd4e7b88fab'
helper_sha='507ca3007ac18bed1a71a6cc7c2c2e7e2c71332bbcfa6cdd90f445571f7549df'
live=R/'06_services/cloud-hub-api/main.py';helper=live.with_name('qf_claim_reply_cache.py')
host=host_identity()
with deployment_lock():
    before=live.read_bytes();new=(D/'main.replay.py').read_bytes();module=(D/helper.name).read_bytes()
    assert sha(before)==old_sha and sha(new)==new_sha and sha(module)==helper_sha
    assert (D/'main.observation.py').read_bytes()==before and not helper.exists() and not helper.is_symlink()
    test=subprocess.run([sys.executable,'-B',str(D/'test_claim_reply.py')],capture_output=True,text=True,timeout=30)
    freeze(D/'reply-tests.json',{'returncode':test.returncode,'stdout':test.stdout,'stderr':test.stderr,'scope':'actual extracted API functions plus private cache, isolated restart/concurrency/restore'})
    assert test.returncode==0
    freeze(D/'reply-preimage.json',{'host':host,'at':datetime.now(timezone.utc).isoformat(),
        'services':services(),'health':health(),'preimage_sha256':old_sha,'candidate_sha256':new_sha,
        'helper_before':'ABSENT','helper_sha256':helper_sha,'cache':'PRIVATE_EPHEMERAL_ISSUED_LEASE_CUSTODY_NOT_EVIDENCE'})
    info=metadata(live)
    try:
        install(helper,module,info)
        install(live,new,info,expected_sha256=old_sha)
        restart();smoke=ready_health()
    except BaseException:
        if sha(live.read_bytes())==new_sha:install(live,before,info,expected_sha256=new_sha)
        restart();restored=ready_health()
        if helper.exists() and sha(helper.read_bytes())==helper_sha:helper.unlink()
        freeze(D/'reply-rollback.json',{'health':restored,'restored_sha256':sha(live.read_bytes())})
        raise
    freeze(D/'reply-deployment.json',{'host':host,'after_sha256':sha(live.read_bytes()),
        'helper_sha256':sha(helper.read_bytes()),'services':services(),'health':smoke,
        'at':datetime.now(timezone.utc).isoformat(),'independent_acceptance':False,
        'no_old_claim_recreated':True,'hermes_restarted':False,'lease_extension':False})
print('CLAIM_REPLY_REPLAY_DEPLOYED_NO_HERMES_OR_ECONOMIC_RESTART')
