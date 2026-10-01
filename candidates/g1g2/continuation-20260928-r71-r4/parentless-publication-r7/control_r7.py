"""Finite main-owned delivery handoff; only native Hermes may sign acceptance."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import socket
import subprocess

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926'
HUB=BASE/'r71-integration'
TARGET=HUB/'parentless-publication-r7/delta1'
CONTROL=HUB/'governance-site-r4/main-owner-parentless-r7-20260928'
PINS={'research_development_publication.py':'720969e002292a186a21b8c06399e0cfe740558a297839fa048ea7723ef6c9c0',
      'research_development_materializer.py':'1d50805ecce7f9fb5b41927cea9ee859ee0a9b178b034bcec7d88d7782053ab0'}


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path,value):
    with path.open('x') as f:
        json.dump(value,f,indent=2,ensure_ascii=False);f.flush();os.fsync(f.fileno())


def verified():
    assert socket.gethostname()=='cloud-hub-01'
    assert {n:sha(ROOT/'10_scripts'/n) for n in PINS}==PINS
    value=json.loads((TARGET/'window-01/qualification.json').read_bytes())
    assert value['actual_rollback_tested'] and value['after']==PINS
    assert (TARGET/'window-01/resumed.json').is_file()


def review():
    verified()
    manifest=TARGET/'frozen-manifest.json'
    files=[]
    for p in sorted(TARGET.rglob('*')):
        if not p.is_file() or p.is_symlink() or any(x in p.parts for x in ['acceptor','scratch','__pycache__']):continue
        if p.name.startswith('._') or p.name in ['frozen-manifest.json','parent.stdout','parent.stderr']:continue
        assert p.stat().st_size<2*1024*1024
        files.append({'path':str(p),'sha256':sha(p),'bytes':p.stat().st_size})
    save(manifest,{'schema_version':'qf_scoped_builder_delivery_v1',
      'manifest_id':'CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-parentless-r7',
      'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','builder':'OpenAI Codex',
      'frozen_at':datetime.now(timezone.utc).isoformat(),'registry_role':'CURRENT_FROZEN_DELIVERY',
      'active_root_sha256':'30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
      'scope':'Two-file explicit parentless template custody, package origin and legacy recovery delta',
      'independent_acceptance':False,'economic_result_delta':0,
      'limitations':['No claim of profitable or valid paid proposal; original idea02 is invalid',
        'First canonical full-history read hit its existing 10-second progress deadline; separate open performance finding',
        'No new research call, quota reset, allocation, dispatch or economic promotion'],
      'files':files})
    out=TARGET/'acceptor';out.mkdir()
    save(out/'delegation.json',{'schema':'main_scoped_engineering_delegation_v1',
      'authority':'Owner same-Mission integration, repair and independent acceptance coordination',
      'scope':'R7 parentless publication/materializer delta only; preserve accepted R4-R6 scopes',
      'manifest':{'path':str(manifest),'sha256':sha(manifest)},'tool_iterations_cap':16,'seconds_cap':360,
      'native_permission_changed':False,'no_retry_after_native_permission_refusal':True})
    query=out/'request.txt'
    query.write_text('''You are Hermes, the independent acceptor for this TWO-FILE R7 delta only. No production implementation, new research allocation, paid proposal, enqueue, notification or release of Main's maintenance fence. Preserve native permission boundaries and your currently registered model/provider. Maximum16 tools/360s, bounded deterministic reads/tests. Do not scan or copy the entire canonical DB. Reserve final calls for your own signed scoped disposition and Registry consumption.

Frozen manifest: '''+str(manifest)+'\nSHA256: '+sha(manifest)+'''

Production pins are in window-01/qualification.json. Independently read preimage/current diff, actual baseline/candidate/restored/final probes, resumed/drain evidence, and independent/independent-review.md plus candidate-receipt-r2.json. Do not take Builder test totals as acceptance. Reuse prior R4-R6 accepted scopes; these two files are the only new production modifications. No old proposal or quota bytes may change.

Root: actual successor06 idea02 has a deliberately parentless MECHANISM request, yet original template and parent context unconditionally look up a previous trial. R7 uses the existing verify_initial_context to select the exact hash-bound descriptor task, keeps null economic parentage, and gives new package provenance a versioned origin. Cached parentless templates revalidate the exact original task, request custody and refs every time. Explicit parent legacy custody bytes stay compatible for interrupted recovery. Wrong provenance/hash, parentless replication, missing/ambiguous parent must remain fail-closed. R7 never fabricates ancestry or independent-mechanism credit.

Actual paid idea02 is NOT a valid economic proposal: strict existing materializer rejects dsl_unknown_field, with other independent lookback and narrative issues preserved in the review. Never repair it to pass. The separate NON_ECONOMIC_FIXTURE in probe_r7.py only builds/replays a package inside readonly/network-isolated bwrap tmpfs; it is not admitted, evaluated or counted as economic evidence. Check this distinction yourself.

One original full-history canonical read exceeded its existing10s progress deadline. baseline.stdout.json is retained one directory above; this is not repaired by R7. For downstream qualification the probe uses actual-history.json, the canonical enqueue5169-to-current matching task/evidence rows, then unchanged received_proposal authentication. This bounded snapshot is not a performance or global-history-completeness acceptance. Raw Worker evidence/request remain available at exact refs. Do not introduce an arbitrary floor in production.

For independent live readonly validation you may invoke probe_r7.py with the exact history SHA from actual-history.json and --expect qualified, --output under your scratch path mounted tmpfs. Root must be readonly and net unshared; use existing canonical_read_anchor if needed, not a DB copy. Alternatively independently inspect and run the data-free negative tests in your permitted output. No artifact from a test may enter production ledgers. Review uses current actual code and original raw materials, not just summaries.

Persist your own P0/P1/P2 and scoped findings. Use unchanged /opt/quant-fabric/10_scripts/hub_canonical_accept.py validate-only then sign ONLY the decision you independently justify. Keep PARTIAL/REJECT when necessary; no full-Mission or economic acceptance. Then refresh existing canonical_delivery_registry.py and read this manifest's row. Record your signature and Registry receipt. Native exit code/tool count alone is not acceptance. Output: '''+str(out)+'\n',encoding='utf-8')
    old=HUB/'deployment-contract-r6/acceptor'
    args=list(json.loads((old/'invocation.json').read_bytes())['args'])
    for i,v in enumerate(args):
        v=v.replace(str(old),str(out)).replace('qf-contract-review-r6-20260928','qf-parentless-review-r7-20260928')
        if v.startswith('--property=RuntimeMaxSec='):v='--property=RuntimeMaxSec=420'
        args[i]=v
    for key,value in {'--run-id':'parentless-publication-r7-20260928','--attempt-id':'two-file-scoped-review',
      '--authorization-ref':'delegation-sha256:'+sha(out/'delegation.json'),'--timeout':'390',
      '--max-turns':'16','--run-budget':'360','--query-file':str(query)}.items():args[args.index(key)+1]=value
    save(out/'invocation.json',{'args':args,'manifest_sha256':sha(manifest),'request_sha256':sha(query),
      'production_edits_allowed':False,'native_approval_policy_changed':False})
    p=subprocess.run(args,capture_output=True,text=True,timeout=20)
    receipt={'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'meaning':'submission, not acceptance'}
    save(out/'launch-receipt.json',receipt);print(json.dumps(receipt))


def resolve():
    verified();manifest=TARGET/'frozen-manifest.json'
    rows=json.loads((ROOT/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())['deliveries']
    found=[r for r in rows if r.get('manifest_sha256')==sha(manifest)];assert len(found)==1
    row=found[0];assert row['canonical_accepted'] is True and row['canonical_revalidation_required'] is False
    assert row['canonical_decision'] in ('ACCEPTED','ACCEPTED_WITH_NOTES')
    signature=Path(row['acceptance_evidence_path'])
    assert signature.parent==ROOT/'15_hub_acceptance' and sha(signature)==row['acceptance_evidence_sha256']
    sig=json.loads(signature.read_bytes())
    assert sig['manifest_sha256']==sha(manifest) and sig['reviewed_by']=='cloud-hub-01 / Hermes'
    owner=json.loads((CONTROL/'owner.json').read_bytes());assert owner['window']['sha256']==sha(TARGET/'window.py')
    for lock in owner['locks']:
        st=(Path('/proc')/str(owner['pid'])/'fd'/str(lock['fd'])).stat();assert (st.st_dev,st.st_ino)==(lock['dev'],lock['ino'])
    helper=BASE/'site_window_checked.py';assert sha(helper)=='1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd'
    spec=importlib.util.spec_from_file_location('site',helper);site=importlib.util.module_from_spec(spec);spec.loader.exec_module(site)
    services=site.services();assert all(v['ActiveState']=='active' and int(v['MainPID'])>1 for v in services.values())
    assert not site.active_tasks()
    p=TARGET/'main-final-resolution.json'
    save(p,{'utc':datetime.now(timezone.utc).isoformat(),'owner':owner,'state':'QUALIFIED_FINAL',
      'production_pins':PINS,'services':services,'registry_readback':row,
      'signature_sha256':sha(signature),'builder_self_acceptance':False,'economic_acceptance':False})
    save(CONTROL/'resolution.json',{'owner':owner,'action':'RELEASE_AFTER_MAIN_RESOLUTION',
      'state':'QUALIFIED_FINAL','evidence':{'path':str(p),'sha256':sha(p)}})
    os.kill(owner['pid'],signal.SIGUSR1);print(json.dumps({'resolution':str(p),'sha256':sha(p)}))


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('action',choices=['review','resolve']);a=ap.parse_args()
    review() if a.action=='review' else resolve()
