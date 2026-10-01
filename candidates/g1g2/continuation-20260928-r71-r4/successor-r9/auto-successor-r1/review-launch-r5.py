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
CANDIDATE=BASE/'finite-migration-r5'
MANIFEST=CANDIDATE/'review-r5/manifest.json'
PIN='224085bba390af51fa626f5f81227f518ad937ef8d4483965aa380be0337ae53'
STATE=ROOT/'09_configs/research_settlement_receiver_state'
EVENT=STATE/'65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d'
CONTROL=EVENT/'repairs/consumer-migration-r5'
REPORT=BASE/'independent-consumer-review-r5'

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
    request=f'''Independent Hermes candidate review, NOT whole Mission/economic/deployed acceptance. You did not implement this change. Builder manually requested this bounded review; do not claim autonomous research. Mission CODEX-QUANT-ROOT-ASCENT-20260909. Actual provider/model/reasoning remain current deepseek/deepseek-flash/high; record observed execution identity. No YOLO/hooks override. Read-only production, no models/research dispatch, no allocation/refund/refill, no messages/network/credentials disclosure.
Frozen candidate: {MANIFEST}, SHA256 {PIN}. Your writable review folder: {REPORT}. Full originals remain readable. Never scan whole SQLite/control graph or copy DB; exact task scope only. Existing production remains old consumer, so signed bootstrap/live receiver are POST-deploy tests, not already passed.
Use at most 8 turns/240 seconds. Deterministic bulk hashes/tests use terminal Python; review actual code and relevant raw slices, not only Builder summaries. First independently verify all 91 manifest rows, originals in history_unchanged, live policy budget/caps and source baseline. Read migration scope/effects; inspect research_proposal_abstention.py, research_development_supply.py authenticate_archival_request+planning_rounds, research_development_material_reopen.py observed_execution_context+resolve, research_consumer_bootstrap.py, deploy_accepted.py and receiver-compat/receiver_identity21.py+regenerate.py. At most needed slices, exact raw paths in manifest accessible. Check original/effective decisions separated, schema versioned, null execution + null MECHANISM parent only honest-abstain after canonical attestation, exact archival envelope/nonce, no future/protected sample claim, budget unchanged, no automatic economic retry, checked owner imports/path/source before execution, signed receiver config acyclic self-ref resolution, locks/CAS/rollback never DB restore. Material is observed prior development DSL, not new market/OOS. Original failed request/decision/evidence preserved and reference verified, first omitted-spec limitation addressed; other limitations NOT claimed resolved.
Run independently: project Python -B -m unittest discover -s {CANDIDATE} -p 'test_*.py' -v (39 tests). Recompute actual original request/decision and evidence hashes, and inspect candidate material-context-r1/receipt.json, descriptor.json, observed-execution-delta.json, candidate-request.json and transport semantics. Run your own bounded negative probes: mutated nonce/timeout, wrong scope/hash, absent consumption, changed parent, protected sample and preserved live DB under code rollback. You may use writable TMPDIR or own review files, not production mutation. Hash only is not behavior evidence. Missing real signed-bootstrap/runtime tests must remain pending, NOT fabricated PASS.
Save your own fresh P0.json (OS/deployed vs candidate/source/current budget identities), P1.json (raw tests + own probes), P2.json (reasoned review, restrictions and applicable pending runtime coverage). If errors/insufficient time/permissions, preserve findings and no signature; do not simply copy Builder conclusions.
If independently justified, sign ONLY this candidate migration/fenced-deployment eligibility as ACCEPTED_WITH_NOTES via unchanged /opt/quant-fabric/10_scripts/hub_canonical_accept.py --manifest {MANIFEST} --p0 {REPORT}/P0.json --p1 {REPORT}/P1.json --p2 {REPORT}/P2.json --decision ACCEPTED_WITH_NOTES --notes 'Candidate migration eligibility only; deployment/live signed bootstrap/receiver behavior, actual research, profitability and whole Mission remain pending'. You alone decide and sign; Builder does not. Use validate-only first if appropriate. Then existing canonical_delivery_registry.py --refresh and exact row readback; preserve your signature path/event/raw evidence in {REPORT}/decision.json. Do not change acceptance standards/authority or candidate bytes. Final answer JSON with actual decision, signature_path and registry_event_id or explicit findings. No self-promotion or economic acceptance.
'''
    REPORT.mkdir(parents=True,exist_ok=True)
    runner.R.freeze(REPORT/'manual-review-origin.json',received)
    receipt,result=runner.native(ROOT,REPORT,config['acceptor_invocation'],request,
        'manifest-sha256:'+PIN,'consumer-migration-r5-qual',max_turns=8,control_dir=CONTROL)
    print(json.dumps({'capture':str(receipt),'native_result':result,'manual_review':True,
        'autonomous_research_successor_proof':False}))

if __name__=='__main__':main()
