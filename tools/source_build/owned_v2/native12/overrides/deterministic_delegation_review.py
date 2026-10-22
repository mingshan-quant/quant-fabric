"""Shared, protected forward criteria selection for one finite delegation.

Publication of this policy is not a Hermes decision. Native intake, real P0/P1/P2,
the original signer and Registry remain necessary; no grant is a prerequisite.
Ordinary/old R2 deliveries keep their original review implementation.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

POLICY = '09_configs/deterministic_delegation_review.json'
SCHEMA = 'hermes_deterministic_delegation_acceptance_manifest_v1'
SCOPE = 'DETERMINISTIC_RESEARCH_DELEGATION_ONLY'
CRITERIA = 'hermes_deterministic_delegation_criteria_v1'
STATE = 'V9_DETERMINISTIC_DELEGATION_FROZEN_CRITERIA_NO_HETEROGENEOUS_TRUST'
REQUIRED = ['owner_exact_identity','native_hermes_intake_identity','independent_source_review',
            'finite_resources_revocation_and_unknown','original_signer_registry_write_time',
            'no_paid_or_trading_authority']
FORBIDDEN = ['active_root_change','old_criteria_or_history_mutation','paid_provider_call',
             'live_trading_or_funds','sealed_OOS_access','economic_gate_change',
             'self_declared_canonical_acceptance']

def need(ok, reason):
    if not ok: raise ValueError('delegation_review:'+reason)

def selected(manifest):
    if ('daily_research_issuer_delegation' in manifest or 'daily_research_parent_allocation' in manifest or manifest.get('schema_version')=='hermes_daily_research_delegation_acceptance_manifest_v1' or str(manifest.get('review_scope','')).startswith('DAILY_RESEARCH_')):return True
    if ('owned_interpreter_probe_grant'in manifest or manifest.get('schema_version')=='owned_D_interpreter_engineering_acceptance_manifest_v1' or manifest.get('review_scope')=='FIXED_D_INTERPRETER_ENGINEERING_ONLY'):return True
    return ('deterministic_issuer_delegation' in manifest or
            manifest.get('schema_version') == SCHEMA or manifest.get('review_scope') == SCOPE)

def _protected(root, path):
    root=Path(root);path=Path(path)
    need(path.is_absolute() and path.is_relative_to(root) and path.resolve()==path,
         'canonical_protected_path')
    for p in (path,*path.parents):
        st=p.lstat()
        need(not stat.S_ISLNK(st.st_mode) and st.st_uid==0 and st.st_mode&0o022==0,
             'protected_publication')
        if p==root:break

def _read(root,path):
    import research_deterministic_grant as g
    _protected(root,path)
    raw=g.raw_file(path,131072)
    return raw,g.decode(raw)

def _sources(root,scope):
    import research_deterministic_grant as g
    import hermes_deterministic_intake as intake
    # A later qualified RUN consumer verifies historical acceptance with its
    # own exact installed sources. Native isolated intake uses its publication.
    run_directory = None
    if scope.get('schema_version') == getattr(g,'RUN_ISSUER_SCHEMA',None):
        profile=g.obj(root,scope['consumer_load_profile'],131072)
        run_directory=g.physical(root,profile['source_directory'])
        g.run_profile_contract(profile,scope['source_pins'])
    installed=Path(g.__file__)==g.physical(root,'10_scripts/research_deterministic_grant.py') or (run_directory is not None and Path(g.__file__)==run_directory/'research_deterministic_grant.py')
    activation=None if installed else intake.protected(g.physical(root,intake.ACTIVATION))
    for name in ('deterministic_delegation_review','hub_canonical_accept',
                 'canonical_delivery_registry','research_deterministic_grant'):
        path=(run_directory/(name+'.py') if run_directory is not None and installed else
              g.physical(root,'10_scripts/'+name+'.py') if installed else
              intake.source_file(root,name+'.py',activation));pin=scope['source_pins'].get(name+'.py')
        module=sys.modules.get(name)
        need(module is not None and Path(module.__file__)==path and
             getattr(module,'_QF_VERIFIED_SOURCE_SHA',None)==pin and
             g.sha(g.raw_file(path,524288))==pin,'qualified_loaded_source:'+name)

def native_intake(root,manifest_path,manifest_sha,*,review_hashes,control_paths):
    """Do not infer Hermes action from a key, UID, reviewer string or callback."""
    import research_deterministic_grant as g
    import hermes_deterministic_intake as intake
    activation=intake.protected(g.physical(root,intake.ACTIVATION))
    intake.native_execution_check(root,activation['request'])
    fresh,_=intake.authority(root,activation['request'],
        signer_phase=Path(sys.argv[0])==intake.source_file(root,'hub_canonical_accept.py',activation))
    request,scope=intake.inputs(root,fresh['request'])
    need(request['manifest']=={'path':str(Path(manifest_path).relative_to(root)),
                              'sha256':manifest_sha},'native_intake_subject')
    need(set(review_hashes)=={'p0','p1','p2','criteria','judge_runtime_attestation'} and
         all(request[n]['sha256']==pin for n,pin in review_hashes.items()),
         'native_intake_review_subjects')
    need(set(control_paths)=={'criteria','judge_runtime_attestation'} and
         all(g.physical(root,request[n]['path'])==Path(p) for n,p in control_paths.items()),
         'native_intake_control_paths')
    current=controls(root,g.obj(root,request['manifest']),control_paths['criteria'],
        control_paths['judge_runtime_attestation'],g.root_identity(root))
    need(all(current[n+'_sha256']==review_hashes[n] and
             Path(current[n+'_path'])==Path(control_paths[n])
             for n in ('criteria','judge_runtime_attestation')),'native_intake_controls_changed')
    intake.final_window(fresh,scope)

def controls(root,manifest,criteria_path,attestation_path,root_sha,*,review_time=None):
    """Exact new scope only. Caller cannot select a policy path or legacy fallback."""
    import research_deterministic_grant as g
    if ('owned_interpreter_probe_grant'in manifest or manifest.get('schema_version')=='owned_D_interpreter_engineering_acceptance_manifest_v1' or manifest.get('review_scope')=='FIXED_D_INTERPRETER_ENGINEERING_ONLY'):
        import owned_D_interpreter_review_v1 as probe
        return probe.controls(root,manifest,criteria_path,attestation_path,root_sha,review_time=review_time)
    if ('daily_research_issuer_delegation' in manifest or 'daily_research_parent_allocation' in manifest or manifest.get('schema_version')=='hermes_daily_research_delegation_acceptance_manifest_v1' or str(manifest.get('review_scope','')).startswith('DAILY_RESEARCH_')):
        import research_daily_envelope_v1 as daily
        return daily.review_controls(root,manifest,criteria_path,attestation_path,root_sha,review_time=review_time)
    root=Path(root)
    need(manifest.get('schema_version')==SCHEMA and manifest.get('review_scope')==SCOPE
         and manifest.get('frozen_review_criteria_required') is True and
         manifest.get('engineering_value_gate_required') is not True,'explicit_delegation_scope')
    scope=manifest.get('deterministic_issuer_delegation')
    need(type(scope) is dict,'scope_object')
    if review_time is None: g.validate_intake_delegation(root,scope)
    else: g.validate_delegation_scope(root,scope,live=False)
    _sources(root,scope)
    raw,policy=_read(root,g.physical(root,POLICY))
    need(set(policy)=={'schema_version','mission','owner_source','active_root_sha256',
                      'criteria','scope_sha256'} and
         policy['schema_version']=='hermes_deterministic_delegation_review_policy_v1' and
         policy['mission']==g.MISSION and policy['owner_source']==scope['owner_source'] and
         policy['owner_source']['sha256']==g.OWNER_SHA and
         len(g.ref(root,policy['owner_source']))==14122 and
         policy['active_root_sha256']==root_sha==g.root_identity(root) and
         policy['scope_sha256']==g.sha(g.encoded(scope)),'policy_owner_root_scope')
    path=g.physical(root,policy['criteria']['path'])
    need(Path(policy['criteria']['path']).parts[0]=='04_reports' and
         Path(criteria_path)==path,'policy_criteria_path')
    cr,criteria=_read(root,path)
    need(g.sha(cr)==policy['criteria']['sha256'] and
         set(criteria)=={'schema_version','criteria_id','frozen_at','active_root_sha256',
                        'delivery_scope','owner_source','scope_sha256','required_proofs','forbidden_outcomes'} and
         criteria['schema_version']==CRITERIA and
         criteria['criteria_id']=='deterministic-delegation-20261011-v1' and
         criteria['delivery_scope']==SCOPE and criteria['owner_source']==policy['owner_source'] and
         criteria['active_root_sha256']==root_sha and
         criteria['scope_sha256']==policy['scope_sha256'] and
         criteria['required_proofs']==REQUIRED and criteria['forbidden_outcomes']==FORBIDDEN,
         'preregistered_criteria_semantics')
    frozen=g.timestamp(criteria['frozen_at']);started=g.timestamp(manifest.get('construction_started_at'))
    checked=datetime.now(timezone.utc) if review_time is None else g.timestamp(review_time)
    need(frozen<started<=checked and g.timestamp(scope['not_before'])<=checked<g.timestamp(scope['expires_at']),
         'criteria_construction_or_delegation_time')
    path=Path(attestation_path)
    need(path.is_absolute() and path.is_relative_to(root/'04_reports'),'attestation_path')
    ar,attestation=_read(root,path)
    need(attestation.get('active_root_sha256')==root_sha and
         type(attestation.get('judge_runtime_mutated_after_criteria_freeze')) is bool and
         attestation.get('review_scope')==SCOPE and
         attestation.get('criteria_sha256')==g.sha(cr) and
         attestation.get('scope_sha256')==policy['scope_sha256'],'attestation_scope_identity')
    return dict(required=True,criteria_path=str(g.physical(root,policy['criteria']['path'])),
                criteria_sha256=g.sha(cr),judge_runtime_attestation_path=str(path),
                judge_runtime_attestation_sha256=g.sha(ar),
                judge_runtime_mutated_after_criteria_freeze=attestation['judge_runtime_mutated_after_criteria_freeze'],
                review_independence_state=STATE)

def acceptance_errors(root,payload,manifest,identity):
    try:
        expected=controls(root,manifest,payload.get('criteria_path'),
                          payload.get('judge_runtime_attestation_path'),
                          identity.get('active_root_sha256'),review_time=payload.get('reviewed_at'))
        need(all(payload.get(k)==v for k,v in expected.items() if k!='required'),
             'signed_controls_drift')
        return []
    except (OSError,ValueError,KeyError,TypeError):
        return ['deterministic_delegation_review_controls_invalid']
