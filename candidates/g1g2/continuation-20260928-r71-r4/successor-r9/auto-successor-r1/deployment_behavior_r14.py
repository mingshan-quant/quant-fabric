"""Run actual CAS/rollback helper on isolated files with mocked qualification."""
from contextlib import ExitStack
from datetime import datetime,timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'receiver-operation-r14'))
import bind_and_deploy as D
import operating_resource as G


def scenario(name):
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        root=Path(tmp).resolve(); here=root/'delivery'; here.mkdir()
        state=root/'state'; state.mkdir()
        active=root/'09_configs/research_settlement_receiver.json';active.parent.mkdir()
        before=b'{"baseline":true}\n';active.write_bytes(before)
        revision=state/'revision.json';revision.write_text('{}\n')
        def reference(p):return dict(path=str(p.relative_to(root)),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        revision_ref=reference(revision)
        value=dict(baseline=False,runner={'path':'fixture'},operating_resource_revision=revision_ref)
        candidate=json.dumps(value).encode();(here/'candidate-config.json').write_bytes(candidate)
        manifest=here/'manifest.json';manifest.write_text(json.dumps({'receiver_operating_config':{'baseline':False,'runner':{'path':'fixture'}}}))
        witness=here/'witness.json';witness.write_text('{}\n')
        proof={k:reference(witness) for k in ('instruction','completion','registration','reconciliation','signature','original_failure')}
        (here/'completed-repair-retirement.json').write_text(json.dumps(proof))
        event='a'*64;pending=state/event
        adapter=SimpleNamespace(_accepted=lambda *a:(reference(witness),b'{"event_id":"fixture_accepted"}'))
        context=dict(revision={'manifest':reference(manifest)},trust=(None,adapter,None,None),
            event={'event_id':event,'policy':{}})
        revoked=False;quiets=0;locks=[]
        def actor(*args):
            if revoked:raise ValueError('fixture_latest_registry_revoked')
        def quiet():
            nonlocal revoked,quiets
            quiets+=1
            if quiets==2:
                if name=='revoked_during_last_quiet':revoked=True
                if name=='config_race':active.write_bytes(b'{"different_owner":true}\n')
        def checked(root,ref):
            p=root/ref['path'];data=p.read_bytes()
            if hashlib.sha256(data).hexdigest()!=ref['sha256']:raise ValueError('fixture_pin')
            return data
        def validate_config(*args):
            if name=='post_switch_failure':raise ValueError('fixture_behavior_failure')
            if name=='consumer_started_before_failure':
                pending.mkdir();raise ValueError('fixture_consumer_owned_current')
        guard=SimpleNamespace(validate=lambda *a:context,decode=json.loads,checked=checked,actor=actor,
            STATE=Path('state'),REVISION=Path('state/revision.json'),locked=G.locked)
        retained={'R':SimpleNamespace(validate_config=validate_config,repair_pending=lambda *a:None)}
        for obj,key,replacement in ((D.E,'ROOT',root),(D.E,'HERE',here),(D.P,'ROOT',root),
                (D.P,'CONFIG_PIN',hashlib.sha256(before).hexdigest()),(D.E,'module',lambda *a:guard),
                (D.E,'retained',lambda:(retained,None)),(D,'quiet',quiet),(sys,'argv',['fixture','--deploy'])):
            stack.enter_context(patch.object(obj,key,replacement))
        out=io.StringIO();stack.enter_context(patch('sys.stdout',out))
        error=None
        try:D.main()
        except ValueError as exc:error=str(exc)
        actual=active.read_bytes();marker=here/'review-r14/deployment.json'
        rollbacks=[json.loads(p.read_text()) for p in (here/'review-r14').glob('rollback-*.json')]
        if name=='success':assert error is None and actual==candidate and marker.exists()
        elif name=='post_switch_failure':assert error and actual==before and rollbacks[-1]['rollback_restored'] is True
        elif name=='revoked_during_last_quiet':assert error=='fixture_latest_registry_revoked' and actual==before and not marker.exists()
        elif name=='config_race':assert error=='immediate_config_cas' and actual==b'{"different_owner":true}\n' and not marker.exists()
        elif name=='consumer_started_before_failure':assert error and pending.exists() and actual==candidate and rollbacks[-1]['rollback_restored'] is False
        return dict(scenario=name,passed=True,error=error,active_sha256=hashlib.sha256(actual).hexdigest(),
            marker_exists=marker.exists(),rollbacks=rollbacks,raw_stdout=out.getvalue())


def main():
    results=[scenario(name) for name in ('success','post_switch_failure','revoked_during_last_quiet',
        'config_race','consumer_started_before_failure')]
    destination=HERE/'deployment-behavior-r14-result.json'
    value=dict(schema_version='isolated_actual_helper_behavior_capture_v1',at_utc=datetime.now(timezone.utc).isoformat(),
        source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        helper_sha256=hashlib.sha256(Path(D.__file__).read_bytes()).hexdigest(),results=results,
        isolation='temporary filesystem; qualification, Registry and systemd mocked; actual os.replace and rollback readback',
        genuine_hmac=False,production_files_written=False,paid_calls=0,independent_acceptance=False)
    with destination.open('x') as stream:json.dump(value,stream,ensure_ascii=False,sort_keys=True,indent=2)
    print(json.dumps(dict(result=str(destination),sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
        passed=len(results),production=False)))


if __name__=='__main__':main()
