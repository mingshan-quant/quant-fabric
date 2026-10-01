"""One bounded, explicitly Builder-initiated independent engineering review."""
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from datetime import datetime,timezone

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
CANDIDATE=BASE/'finite-migration-r6'
MANIFEST=CANDIDATE/'review-r6/manifest.json'
PIN='3ab5abce334b7d867cd3ab0844eb047171667cc95eda65d02c4505099d97f8d2'
STATE=ROOT/'09_configs/research_settlement_receiver_state'
EVENT=STATE/'65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d'
CONTROL=EVENT/'repairs/consumer-migration-r6'
REPORT=BASE/'independent-consumer-review-r6'

def checked(path,pin):
    data=path.read_bytes()
    if path.resolve()!=path or hashlib.sha256(data).hexdigest()!=pin:raise ValueError('review_input_changed:'+str(path))
    return data

def main():
    manifest=json.loads(checked(MANIFEST,PIN))
    for row in manifest['files']:checked(ROOT/row['path'],row['sha256'])
    config_path=ROOT/'09_configs/research_settlement_receiver.json'
    config_raw=config_path.read_bytes();config=json.loads(config_raw)
    auth=config['authorization']
    if auth['native_max_calls']!=6 or auth['per_native_seconds']!=240 or auth['parallel']!=1 or auth['automatic_paid_retries']!=0:
        raise ValueError('review_resource_contract_changed')
    if datetime.now(timezone.utc)>=datetime.fromisoformat(config['expires_at']):raise ValueError('review_resource_expired')
    checked(ROOT/auth['source']['path'],auth['source']['sha256'])
    checked(ROOT/config['acceptor_invocation']['path'],config['acceptor_invocation']['sha256'])
    sys.path.insert(0,str(ROOT/'10_scripts'))
    checked(BASE/'settlement_relay.py','2012c7b0eacfd8aae34e2c3f07d35f1ec22708ed049afdacac52eb4965e5c52b')
    code=checked(BASE/'settlement_runner.py','8f9a714aec271df1d85066bd0e34fb2a70e3b2b017014c25248eb201db459192')
    spec=importlib.util.spec_from_loader('existing_native_capture_runner',loader=None)
    runner=importlib.util.module_from_spec(spec);runner.__file__=str(BASE/'settlement_runner.py')
    exec(compile(code,runner.__file__,'exec'),runner.__dict__)
    with (STATE/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        intents=[]
        for path in STATE.rglob('launch-intent.json'):
            value=json.loads(path.read_bytes())
            if str(value.get('unit','')).startswith('qf-native-'):intents.append(str(path))
        target=CONTROL/'native-attempts/acceptor/launch-intent.json'
        if target.exists():raise ValueError('existing_attempt_observe_only_no_relaunch')
        if len(intents)>=auth['native_max_calls']:raise ValueError('native_budget_exhausted')
        runner.protected(ROOT,CONTROL)
        received={'config_sha256':hashlib.sha256(config_raw).hexdigest(),
            'origin':'EXPLICIT_BUILDER_INITIATED_INDEPENDENT_ENGINEERING_REVIEW',
            'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','manifest':str(MANIFEST),'manifest_sha256':PIN,
            'prior_native_calls':len(intents),'native_max_calls':auth['native_max_calls'],
            'automatic_research_successor_proof':False,'new_allocation':False}
        runner.R.freeze(CONTROL/'config.json',config_raw)
        runner.R.freeze(CONTROL/'received.json',received)
    request=f'''You are independent Hermes reviewing one corrected candidate, NOT deployed/whole-Mission/economic acceptance. You did not implement it. This is Builder-initiated new R6 scope, NOT autonomous research and NOT a retry/resume of old R5. Current native deepseek/deepseek-flash/high; no permission overrides, dispatch, allocation, refund, refill, external messages or credentials disclosure. Max16 turns/240seconds, within remaining original six-call resource cap. Save raw outcomes early, not only last turn.
R6 manifest {MANIFEST}, SHA256 {PIN}, 72 bounded file rows; review folder {REPORT}. Original R5 review session20260930_033841_cd26e3 preserved at {BASE}/independent-consumer-review-r5/capture. It independently verified original17/replacement21, unchanged original policy/request/decision, owner pins, code, byte-identical-copy39tests but did NOT sign, run its own probes or write P0/P1/P2. Reuse valid findings, NOT nonexistent acceptance. R6 keeps the same21 consumer source bytes, fixes rollout quiescence (all native/settlement units active/activating/deactivating +queued jobs +unfinished originalreceiver intents), adds7guardtests (46total), and signed receiver config permits already genuinelyregistered current09 exactly once with bounded config_semantics. Oldroot terminal failure and repair-r1 REGISTERED receipt stay preserved, not promoted to successful native provenance. No resource/expiry/cap change. Hash all R6 manifest rows independently (program, no model dump); inspect only actual changed deploy_accepted.py require_receiver_quiescence and receiver-compat regenerate.py+receiver_identity21.py config_semantics sections, plus relevant full originals if needed. No wholeDB scan/copy.
First create P0.json with your independently verified manifest/hash/original identities/budget/scope/deployed-vs-candidate. Run behavior on a small writable byte-identical code+test copy in YOUR review folder/TMPDIR; candidate directory is read-only and tests need local fixtures. Independently verify copied bytes before tests. Run Python-B unittest discover test_*.py (46); preserve raw log in P1.json. Original prior review wrote its own unexecuted probes at /opt/quant-fabric/09_configs/hermes/cache/scratch/probe_r5.py; inspect/fix YOUR evaluator (not candidate) against actual raw evidence/schema, then execute original evidence hash/canonical policy digest + real null-contract baseline +nonce/hash/parent/positive-contract negative mutations and replay. Actual evidence is /opt/quant-fabric/03_evidence/inbox/2026-09-29T09-46-33_local-01_29086fd1c26e_deepseek_harness_real_research_local-01_20260929T094627Z.json (unwrap evidence envelope if present); exact frozen request /opt/quant-fabric/11_packages/research_supply/economic-loop-c01-finite-governed-successor-09/requests/001/request.json. Don't let evaluator KeyError count as mutation rejection. Material-context-r1 exact original/effective decision +source-bound consumed development DSL +transport proof are manifest-pinned; NOT newmarket/OOS/economic evidence. Existing tests cover preserved liveDB on file rollback, missingconsumption/protectedparent; your own fresh negatives and applicable residual signed-bootstrap/runtime gaps must be explicit. P1/P2 save BEFORE narrative, no long repeated history.
Review accepts candidate eligibility only IF applicable facts/probes justify; signed-bootstrap/live receiver are POST-deploy pending, not circular prerequisites for code eligibility. No invented PASS. You decide ACCEPTED_WITH_NOTES or exact defects. P2.json records evidence scope, restrictions, independence, actual provider/model/reasoning and remaining runtime coverage. For justified eligibility use ORIGINAL unchanged signer: hub_canonical_accept.py --manifest {MANIFEST} --p0 {REPORT}/P0.json --p1 {REPORT}/P1.json --p2 {REPORT}/P2.json --decision ACCEPTED_WITH_NOTES --notes 'Scoped corrected candidate eligibility; actual deployment/signed-bootstrap/runtime/economic outcomes remain pending'. Run validate-only if needed, then actual sign only IF justified. Existing canonical_delivery_registry.py --refresh, exact manifest row readback. Preserve own signature path+event in decision.json and final short JSON. No candidate/production code writes, new standards or authority. If permission/budget/defect prevents completion, save raw findings and no signature. Never claim all Mission accepted or profitability.
'''
    REPORT.mkdir(parents=True,exist_ok=True)
    runner.R.freeze(REPORT/'manual-review-origin.json',received)
    receipt,result=runner.native(ROOT,REPORT,config['acceptor_invocation'],request,
        'manifest-sha256:'+PIN,'consumer-migration-r6-qual',max_turns=16,control_dir=CONTROL)
    print(json.dumps({'capture':str(receipt),'native_result':result,'manual_review':True,
        'autonomous_research_successor_proof':False}))

if __name__=='__main__':main()
