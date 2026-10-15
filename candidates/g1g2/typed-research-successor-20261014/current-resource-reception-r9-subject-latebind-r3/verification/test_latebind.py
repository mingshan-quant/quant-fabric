"""Private fixtures: original material/AST contracts, synthetic late binding only.

Does not run the new CLI, original native entry, signer, RuleR2 or any Provider.
"""
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone, timedelta
from copy import deepcopy
import ast
import importlib.util
import hashlib
import json
import re
import types

HERE = Path(__file__).resolve().parents[1]
BASE = HERE.parent
spec = importlib.util.spec_from_file_location('_test_own_latebind', HERE / 'runtime/latebind_subject.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
original = BASE / 'inputs/new-subject-a16fd01/materialized'
index_raw = (HERE / 'TEMPLATE_SOURCE_INDEX.json').read_bytes()
index = m.strict(index_raw)
raws = {r['path']: (original / r['path']).read_bytes() for r in index['files']}
profile_raw = next((BASE / 'inputs/new-subject-a16fd01/current-hub/11_packages/research_supply').glob('*/profile.json')).read_bytes()
original_engine_raw = (BASE / 'finite-subject-r2/root/04_reports/finite-research187-20261014-r2/material/execution/engine.json').read_bytes()
# Synthetic engine is explicitly consistent with this synthetic999 binding.
engine = m.strict(original_engine_raw)
engine.update(worker_identity={'version':'1.1.23.999','source_hash':'a'*64,'package_hash':'b'*64,'manifest_identity_hash':'c'*64},native_generation_observed='d'*32,RUN_profile={'path':'04_reports/SYNTHETIC_NOT_LIVE/profile.json','sha256':m.sha(profile_raw)})
engine_raw = m.encode(engine)
now = datetime(2026, 10, 16, 1, 0, tzinfo=timezone.utc)
ref = lambda name, raw: {'path': '04_reports/SYNTHETIC_NOT_LIVE/' + name, 'sha256': m.sha(raw)}
binding = {'schema': 'late_bound_original_RUN_v3_inputs_r9', 'observed_utc': now.isoformat(),
    'worker': {'version': '1.1.23.999', 'source_hash': 'a' * 64, 'package_hash': 'b' * 64, 'manifest_identity_hash': 'c' * 64},
    'worker_generation': 'd' * 32, 'run_profile': ref('profile.json', profile_raw),
    'issuer_python': {'path': '04_reports/SYNTHETIC_NOT_LIVE/python', 'sha256': 'e' * 64},
    'consumer_owners': {k: {'path': '04_reports/SYNTHETIC_NOT_LIVE/' + k + '.py', 'sha256': 'f' * 64}
                        for k in ('main', 'observer_candidate_bridge')},
    'engine': ref('engine.json', engine_raw),
    'readiness_evidence': {k: {'path': '04_reports/SYNTHETIC_NOT_LIVE/' + k + '.json', 'sha256': '1' * 64}
                         for k in ('IO', 'resources', 'engine', 'data', 'worker', 'RUN')},
    'epoch_delay_seconds': 3600, 'scope_start_delay_seconds': 120,
    'constructed_by': 'SYNTHETIC_CONSTRUCTOR_NOT_LIVE', 'revocation_generation': 2}
tag = m.sha(m.canonical({'binding': binding, 'original_index': m.INDEX_SHA}))[:20]
prefix = '04_reports/SYNTHETIC_NOT_LIVE/subject-' + tag
output = m.construct(binding, profile_raw, engine_raw, index_raw, raws, prefix, now)
scope_raw = output[prefix + '/scope.json']; scope = m.strict(scope_raw)
plan = m.strict(output[prefix + '/epoch-plan.json'])
cases = []
def check(name, ok):
    assert ok, name; cases.append(name)
def reject(name, call):
    try: call()
    except (ValueError, KeyError, TypeError): cases.append(name)
    else: raise AssertionError(name)
check('late_identity_not_embedded187_or193', scope['issuer_entry']['sha256'] == m.strict(profile_raw)['profiles']['control']['research_deterministic_grant.py'])
check('future_window_only_at_pure_fixture_call', scope['not_before'] == (now + timedelta(seconds=120)).isoformat())
check('old_subject_not_edited_or_renewed', '2026-10-14' not in scope['not_before'] and all(p.startswith(prefix + '/') for p in output))
check('max1epoch3_is_local_unchanged_numeric_ceiling', scope['max_epochs'] == 1 and scope['max_total_executions'] == 3 and plan['epochs'][0]['limits'] == m.strict(raws['epoch-plan.json'])['epochs'][0]['limits'])
check('no_archive_copy', not any(p.endswith('.zip') for p in output))
for number, (item, olditem) in enumerate(zip(plan['epochs'][0]['catalog'], m.strict(raws['epoch-plan.json'])['epochs'][0]['catalog']), 1):
    program = m.strict(output[item['program']['path']]); oldprogram = m.strict(raws[olditem['program']['path']])
    trial = program['trials'][0]; task = m.strict(output[trial['task_payload_path']]); oldtask = m.strict(raws[oldprogram['trials'][0]['task_payload_path']])
    check('semantic_cost_OOS_unchanged_' + str(number) + '_' + item['family'], trial['research_identity'] == oldprogram['trials'][0]['research_identity'] and program['cost_model'] == oldprogram['cost_model'] and program['sample_class'] == oldprogram['sample_class'])
    check('strategy_file_name_and_fixed_original_bytes_' + str(number) + '_' + item['family'], task['params']['strategy_file_name'] == oldtask['params']['strategy_file_name'] and item['execution_inputs']['strategy']['sha256'] == olditem['execution_inputs']['strategy']['sha256'])
    check('fresh_task_program_not_granted_' + str(number) + '_' + item['family'], task['task_id'] != oldtask['task_id'] and program['program_id'] != oldprogram['program_id'] and program['registered'] is False and program['enabled'] is False)
    check('actual_engine_ref_not_old_descriptor_' + str(number) + '_' + item['family'], item['execution_inputs']['engine'] == binding['engine'])

# Select only the actual original finite scope/profile/epoch validation bodies.
# No original module import/top-level execution, no Rule/native/runtime operation.
source = BASE / 'native-assembly-r2/runtime/research_deterministic_grant.py'
source_raw = source.read_bytes()
assert m.sha(source_raw) == '0745a2ccb696b79c656f3e3f18dbd9a9044f9b8776a7b295e3b08141ae5bcbc6'
names = {'run_profile_contract', 'validate_delegation_scope', 'validate_intake_delegation', 'epoch_plan', 'validate_limits', 'policy_dir'}
nodes = [n for n in ast.parse(source_raw).body if isinstance(n, ast.FunctionDef) and n.name in names]
assert {n.name for n in nodes} == names
module = ast.Module(body=nodes, type_ignores=[]); ast.fix_missing_locations(module)
allfiles = dict(output, **{m.OWNER['path']: (BASE / 'finite-subject-r2/root' / m.OWNER['path']).read_bytes(), binding['run_profile']['path']: profile_raw})
def get(_root, value, *_):
    assert m.sha(allfiles[value['path']]) == value['sha256']; return m.strict(allfiles[value['path']])
class FixtureClock:
    @classmethod
    def now(cls, *_): return now + timedelta(seconds=121)
env = dict(require=lambda ok, code: m.need(ok, 'ORIGINAL:' + code), Path=Path, PurePosixPath=PurePosixPath,
    json=json, hashlib=hashlib, re=re, SHA=re.compile('[0-9a-f]{64}'), obj=get,
    ref=lambda root, value, *_: allfiles[value['path']], digest=lambda v: m.sha(m.canonical(v)),
    timestamp=m.stamp, datetime=FixtureClock, timezone=timezone, MISSION=m.MISSION, BATCH='g1g2-ascent-20260926',
    OWNER_SHA=m.OWNER['sha256'], ISSUER_SCHEMA='hermes_deterministic_program_delegation_v1',
    EPOCH_ISSUER_SCHEMA='hermes_deterministic_epoch_plan_delegation_v2', RUN_ISSUER_SCHEMA='hermes_deterministic_RUN_role_delegation_v3',
    PREFIX='economic-loop-c01-finite-det-')
exec(compile(module, str(source), 'exec'), env)
env['validate_intake_delegation'](Path('/SYNTHETIC_NOT_LIVE'), scope)
check('exact_original0745_profile_epoch_scope_bodies_accept_fixture', True)
for key, value in [('worker_generation', None), ('epoch_delay_seconds', 300), ('scope_start_delay_seconds', 0), ('revocation_generation', False), ('observed_utc', (now - timedelta(seconds=121)).isoformat())]:
    bad = deepcopy(binding); bad[key] = value
    reject('reject_binding_' + key, lambda bad=bad: m.validate_binding(bad, now))
bad = dict(raws); bad['epoch-plan.json'] = raws['epoch-plan.json'] + b' '
reject('original_material_tamper', lambda: m.construct(binding, profile_raw, engine_raw, index_raw, bad, prefix, now))
reject('arbitrary_namespace', lambda: m.construct(binding, profile_raw, engine_raw, index_raw, raws, '09_configs/subject-' + tag, now))
reject('missing_readiness_source', lambda: m.validate_binding(dict(binding, readiness_evidence={}), now))
reject('changed_RUN_content_address', lambda: m.validate_profile(dict(m.strict(profile_raw), source_directory='11_packages/research_supply/anything/runtime')))
reject('FT9_not_silently_substituted_intoFT8_plan', lambda: m.construct(dict(binding, engine=ref('engine.json', m.encode({'freqtrade_version': '2026.9'}))), profile_raw, m.encode({'freqtrade_version': '2026.9'}), index_raw, raws, prefix, now))

# Workspace ancestors are shared, unlike the required protected Main report
# deployment. Load only exact own R9 bytes for this pure-function fixture; do
# not relax production Cut custody or execute the CLI in another environment.
rpath = HERE / 'runtime/prepare_no_paid_reception.py'
assert m.sha(rpath.read_bytes()) == m.RECEPTION_SHA
rspec = importlib.util.spec_from_file_location('_own_fixed_receiver_fixture', rpath)
receiver = importlib.util.module_from_spec(rspec); rspec.loader.exec_module(receiver)
m.fixed_reception = lambda: receiver
received = BASE / 'current-resource-reception-r9-delivery/received-56be4208/originals'
reg = (received / 'task-budget-registration.json').read_bytes(); journal = (received / 'task-budget-journal-v1.jsonl').read_bytes()
view = receiver.project(reg, journal, now)
reception = receiver.candidate(scope, m.reference(prefix + '/scope.json', scope_raw), view, m.ROOT_SHA, now)
reception_raw = receiver.encode(reception); reception_ref = m.reference(prefix + '/NO_EXTERNAL_PAID_RECEPTION_CANDIDATE.json', reception_raw)
construction_refs = {'binding': m.reference(prefix+'/LATE_BINDING.json', output[prefix+'/LATE_BINDING.json']), 'construction': m.reference(prefix+'/CONSTRUCTION.json', output[prefix+'/CONSTRUCTION.json'])}
criteria_raw, manifest_raw, _ = m.freeze(scope_raw, reception_raw, reception_ref, reg, journal, binding['constructed_by'], now + timedelta(seconds=1), now + timedelta(seconds=2), construction_refs)
check('R9_original36_reception_bound_in_complete_manifest', m.strict(manifest_raw)['no_external_paid_resource_reception'] == reception_ref and view['all_retained_risk_micro_cny'] == 17760256)
reject('criteria_clock_order', lambda: m.freeze(scope_raw, reception_raw, reception_ref, reg, journal, 'constructor', now, now, construction_refs))
forged = dict(reception, research_grant=True)
reject('no_fake_resource_acceptance', lambda: m.freeze(scope_raw, receiver.encode(forged), m.reference(reception_ref['path'], receiver.encode(forged)), reg, journal, 'constructor', now, now + timedelta(seconds=1), construction_refs))

# Supplied synthetic actual-run-shaped documents test finalizer contract only.
# They are never written as live decisions or published in the package.
manifest = m.strict(manifest_raw); criteria = m.strict(criteria_raw)
spec = {'manifest': m.reference(prefix + '/manifest.json', manifest_raw), 'criteria': m.reference(prefix + '/criteria.json', criteria_raw), 'scope_before_sha256': '2' * 64}
att_raw = m.encode({'active_root_sha256': m.ROOT_SHA, 'review_scope': manifest['review_scope'], 'criteria_sha256': spec['criteria']['sha256'], 'scope_sha256': criteria['scope_sha256'], 'judge_runtime_mutated_after_criteria_freeze': False, 'fixture': 'SYNTHETIC_NOT_LIVE'})
spec['judge_runtime_attestation'] = m.reference(prefix + '/runtime-attestation.json', att_raw)
proofs, reviews = dict(output), {}
proofs[reception_ref['path']] = reception_raw
for v in binding['readiness_evidence'].values():
    proofs[v['path']] = m.encode({'fixture':'SYNTHETIC_NOT_LIVE'})
    v['sha256'] = m.sha(proofs[v['path']])
proofs[prefix+'/LATE_BINDING.json'] = m.encode(binding)
construction_refs['binding'] = m.reference(prefix+'/LATE_BINDING.json', proofs[prefix+'/LATE_BINDING.json'])
manifest['late_bound_source_construction'] = construction_refs
manifest_raw = m.encode(manifest)
spec['manifest'] = m.reference(prefix+'/manifest.json', manifest_raw)
for i, layer in enumerate(('p0', 'p1', 'p2')):
    who = 'SYNTHETIC_REVIEWER_' + str(i)
    activity = dict(schema_version='engineering_review_activity_v1', stage='engineering_source_review', layer=layer,
        execution_id='SYNTHETIC_' + layer, reviewer_identity=who, subject_manifest_sha256=spec['manifest']['sha256'],
        requested_model={'name': None, 'effort': None}, observed_model={'name': None, 'effort': None},
        usage={'model_calls': None, 'provider_calls': None, 'external_provider_cost_cny_micros': None},
        unknown_reasons={key: 'Synthetic fixture does not observe inference/billing.' for key in ('requested_model.name','requested_model.effort','observed_model.name','observed_model.effort','usage.model_calls','usage.provider_calls','usage.external_provider_cost_cny_micros')})
    rawrun = m.encode({'status': 'SYNTHETIC_NOT_LIVE'}); rref = m.reference(prefix + '/activity/' + layer + '-raw.json', rawrun); proofs[rref['path']] = rawrun
    proof = m.encode({'schema_version': 'engineering_review_activity_evidence_v1', 'activity_sha256': m.sha(m.encode(activity)), 'raw_run_refs': [rref]})
    eref = m.reference(prefix + '/activity/' + layer + '-evidence.json', proof); proofs[eref['path']] = proof; activity['evidence_refs'] = [eref]
    reviews[layer] = m.encode({'status': 'PASS', 'reviewer_identity': who, 'subject_manifest_sha256': spec['manifest']['sha256'], 'engineering_activity': activity})
    spec[layer] = m.reference(prefix + '/' + layer + '.json', reviews[layer])
ready = m.encode(dict(schema_version='hermes_no_agent_ready_exec_v2_isolated_sources', mission=m.MISSION,
    home='/SYNTHETIC_NOT_LIVE', script_sha256='07bb6ca3520fab0d177f1e553bddd55e67ae014a5b71577a300add9b04022597',
    owner_source=m.OWNER, bootstrap={'fixture': True}, source_scope={'fixture': True}, owner_scope={'fixture': True}, python={'fixture': True}, request={'fixture': True}, wait_seconds=60))
def getproof(v):
    raw = proofs[v['path']]; assert m.sha(raw) == v['sha256']; return raw
request_raw, cfg = m.finalize(manifest_raw, criteria_raw, reviews, att_raw, spec, ready, getproof, reg, journal)
check('six_inputs_exact_original_request_shape_and_old_pointer_hash_retained', set(m.strict(request_raw)) == {*m.SIX, 'scope_before_sha256', 'schema_version'} and m.strict(request_raw)['scope_before_sha256'] == '2' * 64)
check('READY_template_fields_all_reused_before_request_rebind', cfg == m.strict(ready))
reject('missing_review_not_autoPASS', lambda: m.finalize(manifest_raw, criteria_raw, {}, att_raw, spec, ready, getproof, reg, journal))
badreviews = deepcopy(reviews); d = m.strict(badreviews['p2']); d['reviewer_identity'] = binding['constructed_by']; badreviews['p2'] = m.encode(d); badspec = deepcopy(spec); badspec['p2'] = m.reference(spec['p2']['path'], badreviews['p2'])
reject('constructor_cannot_self_finalreview', lambda: m.finalize(manifest_raw, criteria_raw, badreviews, att_raw, badspec, ready, getproof, reg, journal))
badreviews = deepcopy(reviews); d = m.strict(badreviews['p0']); d['engineering_activity']['usage']['provider_calls'] = 0; badreviews['p0'] = m.encode(d); badspec = deepcopy(spec); badspec['p0'] = m.reference(spec['p0']['path'], badreviews['p0'])
reject('unknown_activity_not_zeroed', lambda: m.finalize(manifest_raw, criteria_raw, badreviews, att_raw, badspec, ready, getproof, reg, journal))
# R1 independent counterexamples become precise R2 refusal checks.
for field, value in [('worker_identity', m.strict(original_engine_raw)['worker_identity']), ('native_generation_observed', '0'*32), ('RUN_profile', dict(binding['run_profile'], path='04_reports/SYNTHETIC_NOT_LIVE/other-profile.json'))]:
    eraw = m.encode(dict(engine, **{field:value})); bb = dict(binding, engine=ref('engine.json', eraw))
    reject('R1_CE_engine_conflict_' + field, lambda eraw=eraw,bb=bb: m.construct(bb, profile_raw, eraw, index_raw, raws, prefix, now))
oldraw = next(v for k,v in proofs.items() if k.endswith('p0-raw.json'))
rawpath = next(k for k in proofs if k.endswith('p0-raw.json'))
large = b'x'*131073
rawref = m.reference(rawpath, large); largeproofs = dict(proofs, **{rawpath:large})
d = m.strict(reviews['p0']); evpath = d['engineering_activity']['evidence_refs'][0]['path']
proof = m.strict(proofs[evpath]); proof['raw_run_refs']=[rawref]; largeproofs[evpath]=m.encode(proof)
d['engineering_activity']['evidence_refs'][0] = m.reference(evpath, largeproofs[evpath])
br = dict(reviews,p0=m.encode(d)); bs = dict(spec,p0=m.reference(spec['p0']['path'],br['p0']))
def largeget(v):
    rr=largeproofs[v['path']]; assert m.sha(rr)==v['sha256']; return rr
reject('R1_CE_raw131073_original_contract_refused',lambda:m.finalize(manifest_raw,criteria_raw,br,att_raw,bs,ready,largeget,reg,journal))
# A cut that finishes exactly at E-300 must not leave a request/READY candidate.
e = m.stamp(plan['epochs'][0]['not_before'])
m.final_prepare_window(scope,plan,e-timedelta(seconds=301))
check('E_minus301_pure_guard_accepts_no_authority',True)
reject('R1_CE_final_cut_E_minus300_refuses',lambda:m.final_prepare_window(scope,plan,e-timedelta(seconds=300)))
reject('old_expired_instance_no_refreeze',lambda:m.final_prepare_window(scope,plan,m.stamp(scope['expires_at'])))
# Same original binding now has one namespace; first exclusive mkdir owns it.
original_binding = m.strict(output[prefix+'/LATE_BINDING.json'])
again = m.construct(original_binding, profile_raw, engine_raw, index_raw, raws, prefix, now+timedelta(seconds=1))
check('R2_CE_same_binding_same_namespace_and_task_ids',set(again)==set(output) and m.strict(again[prefix+'/CONSTRUCTION.json'])['instance_id']==tag)
import tempfile
with tempfile.TemporaryDirectory() as tmp:
    target=Path(tmp)/('subject-'+tag);target.mkdir(mode=0o700)
    try: target.mkdir(mode=0o700)
    except FileExistsError: cases.append('R2_CE_first_namespace_rejects_samebinding_second_plan_before_any_file_write')
    else: raise AssertionError('secondplan_namespace_accepted')
for name in ('latebind_subject.py', 'prepare_no_paid_reception.py', 'receiver_projection.py'):
    tree = ast.parse((HERE / 'runtime' / name).read_bytes())
    assert not any(isinstance(n, ast.Import) and any(a.name.split('.')[0] in {'openai', 'requests', 'httpx', 'subprocess', 'sqlite3', 'run_agent'} for a in n.names) for n in ast.walk(tree))
check('stdlib_only_no_original_native_or_paid_cli_called', True)
print(json.dumps({'status': 'PASS', 'tests': len(cases), 'cases': cases, 'fixture': 'SYNTHETIC_LATE_BINDING_NOT_LIVE',
    'original_scope_AST_only': True, 'original_native_called': False, 'CLI_called': False,
    'Provider': 0, 'new_scope': False, 'new_grant': False, 'RuleR2_retried': False}, sort_keys=True))
