"""Freeze a narrow receiver closeout review, not a research or Source24 release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import scoped_review_r13 as Q

def raw(path):
    Q.require(path.resolve()==path and path.is_file(), 'physical_owned_input')
    with path.open('rb') as f: body=f.read(2097153)
    Q.require(len(body)<=2097152, 'small_input')
    return body

def freeze(path, value):
    body=value if isinstance(value,bytes) else (json.dumps(value,ensure_ascii=False,
        sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        Q.require(raw(path)==body,'owned_freeze_conflict')
        return
    with path.open('xb') as f:
        f.write(body);f.flush();os.fsync(f.fileno())

def reference(path):
    return dict(path=str(path.relative_to(Q.ROOT)),sha256=hashlib.sha256(raw(path)).hexdigest())

def main(phase):
    g,_,_,_=Q.helpers()
    resource=g.decode(g.raw(Q.RESOURCE))
    source_path=Q.OLD/'source60-manifest.actual.json'
    Q.require(reference(source_path)['sha256']=='a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6',
        'accepted_source60_identity')
    prior=json.loads(raw(source_path))
    proof_path=Q.OLD/'original-63-custody.fenced.actual.json'
    Q.require(reference(proof_path)['sha256']=='6d1a81d8b8a620fde2d10f9d51d27f7318530d4e7f866a8c73490a49c8f6f65f',
        'original_fenced_proof')
    proof=json.loads(raw(proof_path))['original_proof']
    terminal=Q.HERE.parent/'receiver-terminal-r13/retire_epoch_r13.py'
    intent=lambda p:dict(path=str(Q.intent(p).relative_to(Q.ROOT)),
        unit='qf-native-'+Q.purpose(p)['run_id'])
    scope=dict(schema_version='receiver_terminal_r13_v1',
        event_id='a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be',
        candidate=reference(terminal),original_engineering_manifest=proof['engineering_manifest'],
        original_child_manifest=proof['child_manifest'],
        original_registration=proof['completion_candidate']['registration'],
        expected_registry_sha256='6837422a22f3ba437bf7f9bdd7da902794841496a8500f7d03922b6283b725bf',
        expected_config_sha256='ed3b86024504af8c9a1d19a53b962ee5919f4fca33ff7a427af0cc462d6b0919',
        native_intents=63,max_events=4,action='RETIRE_EXHAUSTED_EXACT_EPOCH',
        paid_calls=0,database_restore=False,fenced_original_proof=reference(proof_path),
        qualified_resource_revision=reference(Q.RESOURCE),
        qualified_native_intent=intent('qualification'),
        failed_h64=resource['recovery_contract']['failed_intent'],
        retired_old_runtime_intent_path=resource['recovery_contract']['retired_unspent_runtime_intent_path'],
        recovery_contract=resource['recovery_contract'])
    request=Q.HERE/(phase+'-request.txt')
    paths=[Path(__file__).resolve(),Q.HERE/'scoped_review_r13.py',
        Q.HERE/'consume_review_r13.py',source_path,proof_path,Q.OLD/'preconditions.actual.json',
        Q.RESOURCE,Q.UPPER,Q.PRIOR_RESOURCE,request,terminal,
        terminal.with_name('test_retire_epoch_r13.py'),terminal.with_name('DELIVERY.md'),
        terminal.with_name('test_lifecycle_reuse.py'),terminal.with_name('tests-first-failure.txt'),
        terminal.parent.parent/'receiver-terminal-r12/test_retire_epoch_r12.py',
        Q.HERE/'test_consumer_record.py',Q.HERE/'raw-tests-r2.txt',Q.HERE/'raw-tests-Hub-r2.txt']
    paths += [Q.ROOT/ref['path'] for key,ref in resource['recovery_contract'].items()
        if key != 'retired_unspent_runtime_intent_path']
    diagnostics={name:reference(Q.OLD/name) for name in (
        'adjudicate_h64_predicates.py','H64-predicate-adjudication.builder.json',
        'verifier.original.H64.py','reviewer-path-replay.builder.raw.txt')}
    paths += [Q.OLD/name for name in diagnostics]
    # Referencing the original 54-file custody graph does not copy its contents.
    paths += [Q.ROOT/proof['engineering_manifest']['path'],
              Q.ROOT/proof['child_manifest']['path'],
              Q.ROOT/proof['completion_candidate']['registration']['path']]
    for name in ('raw-tests.txt','raw-tests-r2.txt','raw-tests.json','SHA256SUMS'):
        p=terminal.with_name(name)
        if p.is_file():paths.append(p)
    manifest=dict(schema_version=prior['schema_version'],task_id=prior['task_id'],
        builder='OpenAI Codex',registry_role='CURRENT_FROZEN_DELIVERY',
        manifest_id='closure-r13-terminal-'+phase+'-r2',
        scope='EXACT_POST_REGISTRATION_TERMINAL_ONLY',
        applicability='THIS_TARGET_AUTHORIZES_ONLY_EXACT_SPENT_RECEIVER_CLOSEOUT; TRANSPORT_IS_NOT_RELEASED',
        scoped_review_resource=resource,scoped_review_resource_reference=reference(Q.RESOURCE),
        recovery_contract=resource['recovery_contract'],no_runtime_authority=True,
        builder_diagnostics=dict(authority='BUILDER_READ_ONLY_NOT_ACTOR_SIGNATURE',
            files=diagnostics),
        receiver_terminal_r13=scope,
        consumer_migration_scope=prior['consumer_migration_scope'],
        consumer_owner_scope=prior['consumer_owner_scope'],
        candidate_sources={'receiver_terminal_r13':reference(terminal)},
        current_deployment_state='CANDIDATE_NOT_DEPLOYED',
        economic_evidence=False,economic_dispatch=False,new_research_allocation=False,
        source24_changed=False,database_restore=False,
        old_unknown_and_all_consumption_retained=True,
        no_authority_for_new_events=True,independent_acceptance_required=True)
    rows={}
    for path in paths:
        row=dict(**reference(path),bytes=len(raw(path)))
        Q.require(row['path'] not in rows or rows[row['path']]==row,'duplicate_ref_conflict')
        rows[row['path']]=row
    manifest['files']=list(rows.values())
    Q.require(len(rows)<=96,'small_frozen_scope')
    paths += [Q.PREPARED_V1, Q.HERE/'qualification/manifest.json']
    paths += list((Q.HERE/'pre-c3-c4-freeze').glob('*.py'))
    for p in paths:
        row=dict(**reference(p),bytes=len(raw(p)))
        Q.require(row['path'] not in rows or rows[row['path']]==row,'duplicate_ref_conflict')
        rows[row['path']]=row
    manifest['files']=list(rows.values())
    target=Q.ROOT/Q.purpose(phase)['target_path']
    freeze(target,manifest)
    print(json.dumps(reference(target)))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--phase',choices=Q.PHASES,required=True)
    main(parser.parse_args().phase)
