#!/usr/bin/env python3
"""Carver's independent, fixed-delivery R29v2 technical evaluator; not a signer."""
import argparse
import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
HERE = BASE / 'parent-origin-r29-v2'
MANIFEST_SHA = '30ef8af19e25884e815044ecd92e3a27d4d1b5b83e1f7bd3f606c43a6d2ef30b'
MANIFEST_BYTES = 36245
EXTRA_PINS = {
    'artifact_rebind_template.py': 'e70a30c81969c6a48cccd04d2a79573b76ad498a68c5aea2f8cfb6f705d9d6d6',
    'research_program_recovery.py': '7f0ecb195c52d8ac3759fa4659102016450a589a2f804e7f348777a9625e42b4',
    'strategy_compatibility.py': 'beeb8d74a18b4ef53ff0439e70ab3516fdf36c5caa08ae23919f5714915f4326',
    'development_economic_interpretation.py': '1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6',
    'paired_research_contract.py': 'c167d6e6e02c970a4084a917afd66cb3f54ec1602f938d6aef830db1958dac90',
}
REQUEST_SHA = '4c1b71f126f2ec896b7254f0f3a8a5f48daf47244b06f938a5aa97f2852b8524'
PROGRAM_SHA = '4fbb7420cc6ae4c1bea5fb61a49d02a42f643a1558ee668243ee5bb0465fe94a'
TASK_SHA = '171c015db67c2406595f52887caba9b2c5d41d9be25a6ed293885ce6399d8b0e'
PARENT_EVIDENCE_SHA = '3703c0cc836cf9724af3f9ac22dc685649048de1735d7466844138c585c568bd'
MODEL_SHA = 'fd33efaff38db065556b7b69d65a72e22a03a4b3e18440320ead1ee12dbe77b2'
P_LINEAGE = '83e4e314051dde81b841877d2e3c1d93412dbd461af49d1881f691737a727f69'
ORIGIN_REQUEST_SHA = '401f83fa64573f6e3774e2000bebb3146da2617db0dffeea155fe2df1d3d9205'
ORIGIN_MODEL_SHA = 'e5d5e6f4860d83497777c302dc4747cf97b0c589a63fcb89e19bf69691307561'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp():
    return datetime.now(timezone.utc).isoformat()


class BoundaryError(RuntimeError):
    pass


def worker():
    sys.dont_write_bytecode = True
    start = time.monotonic()
    result = {'schema': 'carver_independent_r29v2_evaluation_v1', 'author': 'Carver',
              'started_at': stamp(), 'manifest_sha256': MANIFEST_SHA,
              'manifest_bytes': MANIFEST_BYTES, 'manifest_rows': 59,
              'custody_checks': [], 'dynamic_checks': [], 'findings': [],
              'signed': False, 'acceptance_issued': False, 'deployment_authorized': False,
              'production_writes': False, 'dispatch': False, 'model_calls': 0,
              'full_filesystem_materialization': False, 'filesystem_crash_recovery_tested': False}
    snapshots, denied, dependency_reads = {}, [], {}

    def audit(event, args):
        reason = None
        if event == 'open':
            mode, flags = args[1], args[2]
            if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                    isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
                reason = 'write_open'
        elif event == 'sqlite3.connect':
            if not isinstance(args[0], str) or not args[0].startswith('file:') or '?mode=ro' not in args[0]:
                reason = 'sqlite_not_readonly'
        elif event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.rename', 'os.link', 'os.symlink',
                       'os.chmod', 'os.chown', 'os.truncate', 'os.utime', 'os.system',
                       'subprocess.Popen', 'socket.connect', 'socket.bind', 'ctypes.dlopen'}:
            reason = event
        if event == 'import' and args[0] in {'research_consumer_bootstrap', 'observer_candidate_bridge',
                                           'self_operating_daemon', 'main', 'uvicorn'}:
            reason = 'startup_import:' + args[0]
        if reason:
            denied.append(reason)
            raise BoundaryError(reason)

    sys.addaudithook(audit)

    def checked(path, expected=None, size=None):
        p = Path(path)
        if not p.is_absolute():
            p = ROOT / p
        require(not any(q.is_symlink() for q in (p, *p.parents)), 'input_symlink:' + str(p))
        require(p.is_file() and p.stat().st_size <= 32 * 1024 * 1024, 'input_missing_or_size:' + str(p))
        raw = p.read_bytes()
        require(expected is None or sha(raw) == expected, 'input_hash:' + str(p))
        require(size is None or len(raw) == size, 'input_bytes:' + str(p))
        snapshots[str(p)] = sha(raw)
        return raw

    def reference(ref):
        p = Path(ref['path'])
        if not p.is_absolute():
            require('..' not in p.parts, 'reference_escape')
            p = ROOT / p
        p.resolve().relative_to(ROOT)
        return json.loads(checked(p, ref['sha256']))

    def run(name, callback, dynamic=False):
        target = result['dynamic_checks' if dynamic else 'custody_checks']
        try:
            details = callback()
            target.append({'id': name, 'status': 'PASS', 'details': details})
            return True
        except Exception as exc:
            severity = 'P0' if isinstance(exc, BoundaryError) else 'P1'
            details = {'exception': type(exc).__name__, 'reason': str(exc)[:800]}
            target.append({'id': name, 'status': 'FAIL', 'severity': severity, 'details': details})
            result['findings'].append({'severity': severity, 'check': name, **details})
            return False

    def rejected(callback, reason):
        try:
            callback()
        except ValueError as exc:
            require(str(exc) == reason, 'wrong_rejection:expected=' + reason + ';observed=' + str(exc))
            return {'expected_rejection': reason, 'observed_rejection': str(exc)}
        raise ValueError('accepted_invalid_case:' + reason)

    def status():
        out = {'observed_at': stamp()}
        for name, p in [('acceptance_receipt_present', HERE / 'acceptance/actor-receipt.json'),
                        ('deployment_record_present', HERE / 'review/deployment.json')]:
            out[name] = p.exists()
            if p.exists():
                out[name + '_sha256'] = sha(p.read_bytes())
        p = HERE / 'completion/outcome.json'
        if p.exists():
            raw = p.read_bytes()
            j = json.loads(raw)
            out['completion'] = {k: j.get(k) for k in ('status', 'error', 'automatic_retry')}
            out['completion_sha256'] = sha(raw)
        return out

    def custody():
        nonlocal manifest, scope, policy, plan
        require(os.environ.get('QF_ROOT', str(ROOT)) == str(ROOT), 'QF_ROOT_not_actual_ROOT')
        manifest = json.loads(checked(HERE / 'review/manifest.json', MANIFEST_SHA, MANIFEST_BYTES))
        require(manifest['manifest_id'] == 'g1g2-ascent-20260926-r29-v2-referenced-parent-contract', 'manifest_identity')
        rows = manifest['files']
        require(len(rows) == 59 and len({r['path'] for r in rows}) == 59, 'manifest_cardinality')
        for r in rows:
            require(not Path(r['path']).is_absolute() and '..' not in Path(r['path']).parts, 'manifest_path')
            checked(r['path'], r['sha256'], r['bytes'])
        for key in ('prior_manifest', 'prior_acceptance', 'prior_migration'):
            reference(manifest[key])
        accepted = reference(manifest['prior_migration'])['scope']
        scope = reference({'path': str(HERE / 'review/consumer_migration_scope.json'),
                           'sha256': '4504b30e49026976710ef5d91282b986d6515fd76639b0f7f5f6d89a70172bc3'})
        require(scope == manifest['consumer_migration_scope'], 'scope_manifest_mismatch')
        require(accepted['replacement_source_pins'] == manifest['original_source_pins'], 'R27_current_source_pins')
        for name, pin in manifest['original_source_pins'].items():
            checked(ROOT / '10_scripts' / name, pin)
        for name, pin in EXTRA_PINS.items():
            checked(ROOT / '10_scripts' / name, pin)
        for field in ('policy', 'policy_id', 'original_descriptors', 'original_source_pins',
                      'effects', 'proposal_layout_resume', 'renderer_revision'):
            require(scope[field] == accepted[field], 'R27_scope_changed:' + field)
        changed = {k for k, v in scope['replacement_source_pins'].items()
                   if v != accepted['replacement_source_pins'].get(k)}
        require(changed == {'research_development_supply.py', 'research_development_publication.py'}, 'scope_nonparent_edits')
        for refs in (scope['original_descriptors'], scope['replacement_descriptors']):
            for ref in refs.values():
                reference(ref)
        for p, pin in manifest['history_unchanged'].items():
            checked(p, pin)
        require(len(manifest['history_unchanged']) == 4, 'history_count')
        policy = reference(scope['policy'])
        plan = reference(scope['proposal_layout_resume'])
        require(datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00')) > datetime.now(timezone.utc), 'policy_expired_now')
        require(manifest['candidate_deployed'] is False and manifest['new_allocation'] is False
                and manifest['economic_promotion'] is False and manifest['new_model_proposals'] == 0, 'manifest_authority_effect')
        checked(ROOT / '09_configs/research_programs_v1.json',
                sha(checked(HERE / 'review/registry-before.json')))
        return {'rows_verified': 59, 'all_bytes_and_hashes': True,
                'scope_changed_sources': sorted(changed), 'policy_expires_at': policy['expires_at'],
                'R27_receipt_check': 'byte custody only; not signature acceptance'}

    def deltas():
        edits = {
            'research_development_supply.py': [("'parent_lineage':parent_params['parent_lineage']", "'parent_lineage':parent_params['semantic_lineage_sha256']")],
            'research_development_publication.py': [
                ("'mechanism_family_lineage_sha256':identity,'parent_lineage':p['parent_lineage']", "'mechanism_family_lineage_sha256':identity,'parent_lineage':p['semantic_lineage_sha256']"),
                ("'mechanism_family_lineage_sha256','parent_lineage')},\n      'parent_candidate_ids'", "'mechanism_family_lineage_sha256')},\n      'parent_lineage':p['semantic_lineage_sha256'],\n      'parent_candidate_ids'")],
        }
        for name, pairs in edits.items():
            before = checked(HERE / 'preimage' / name, manifest['original_source_pins'][name])
            require(before == checked(ROOT / '10_scripts' / name), 'preimage_not_live:' + name)
            text = before.decode()
            for old, new in pairs:
                require(text.count(old) == 1, 'edit_site_count:' + name)
                text = text.replace(old, new)
            require(text.encode() == checked(HERE / name, scope['replacement_source_pins'][name]), 'wholefile_diff:' + name)
        lp = json.loads(checked(HERE / 'review/launcher-plan.json'))
        require(lp == manifest['launcher_plan'] and len(lp['launchers']) == 4, 'launcher_plan')
        for row in lp['launchers']:
            before = checked(row['target'], row['before_sha256'])
            require(before == checked(HERE / 'preimage/launchers' / Path(row['staged_path']).name), 'launcher_preimage')
            require(before.count(lp['old_prefix'].encode()) == 1, 'launcher_prefix_count')
            require(before.replace(lp['old_prefix'].encode(), lp['new_prefix'].encode()) ==
                    checked(row['staged_path'], row['after_sha256']), 'launcher_wholefile_diff')
        reference(lp['receiver_config_unchanged'])
        for p, pin in lp['unchanged_production_owner_pins'].items():
            checked(p, pin)
        return {'changed_files': 2, 'edit_sites': 3, 'launchers_byte_verified_not_imported': 4}

    manifest = scope = policy = plan = None
    result['production_observation_before'] = status()
    ready = run('fixed_manifest_R27_scope_history_policy', custody)
    if ready:
        ready = run('wholefile_three_edits_four_launchers', deltas)

    if ready:
        try:
            sys.path.insert(0, str(ROOT / '10_scripts'))
            import research_development_supply as S
            import research_proposal_layout_resume as L
            import deterministic_hypothesis_dsl as D
            import research_development_materializer as Z
            import research_program_controller as C
            from research_development_supply_contract import normalize_proposal

            def candidate(name):
                p = HERE / (name + '.py')
                spec = importlib.util.spec_from_file_location('_carver_' + name, p)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module

            CS = candidate('research_development_supply')
            P = candidate('research_development_publication')
            request, old, received, derived, trace, original = L.authenticated(ROOT, policy, plan)
            checked(original / 'request.json', REQUEST_SHA)
            require(received['reference']['sha256'] == MODEL_SHA, 'fd33_model_binding')
            checked(received['reference']['path'], MODEL_SHA)
            require(old['status'] == 'PROPOSAL_REJECTED', 'old_rejection_not_retained')
            proxy = original / 'corrections/layout-v1' / scope['proposal_layout_resume']['sha256']
            checked(proxy / 'request.json', REQUEST_SHA)
            template = {k: {**v, 'path': str(S.checked(ROOT, v))}
                        for k, v in json.loads(checked(proxy / 'materializer-template.json')).items()}
            for ref in template.values():
                checked(ref['path'], ref['sha256'])
            model = copy.deepcopy(received['model'])
            model['freqtrade_followup']['execution_contract'] = derived
            proposal = normalize_proposal(model, prior_keys=set(), validate_dsl=D.validate_execution_contract,
                                          feature_scope=request['context']['material_projection']['feature_scope'])
            require(proposal['experiment_kind'] == 'MECHANISM' and proposal['parent_lineage'] is None, 'actual_proposal_shape')
            previous = reference(request['predecessor_program'])
            require(request['predecessor_program']['sha256'] == PROGRAM_SHA, 'predecessor_binding')
            trial = next(t for t in previous['trials'] if t['trial_id'] == request['context']['parent_trial'])
            require(trial['task_payload_sha256'] == TASK_SHA, 'parent_trial_task_binding')
            task = reference({'path': trial['task_payload_path'], 'sha256': TASK_SHA})
            params = task['params']
            require(params['semantic_lineage_sha256'] == P_LINEAGE and params['parent_lineage'] is None,
                    'actual_P_G_identity')
            _, evidence = C._program_runtime(previous, ROOT, deadline_monotonic=time.monotonic() + 20, evidence_only=True)
            require(evidence[trial['trial_id']]['sha256'] == PARENT_EVIDENCE_SHA, 'canonical_parent_evidence_binding')
            for ref in request['context']['parent_evidence_refs']:
                reference(ref)
            checked(evidence[trial['trial_id']]['path'], PARENT_EVIDENCE_SHA)
            require(PARENT_EVIDENCE_SHA != MODEL_SHA and received['reference']['task_id'] == request['task']['task_id'],
                    'evidence_roles_conflated')
            result['actual_bindings'] = {'request_sha256': REQUEST_SHA, 'parent_program_sha256': PROGRAM_SHA,
                                        'parent_task_sha256': TASK_SHA, 'parent_trial': trial['trial_id'],
                                        'P': P_LINEAGE, 'G': params['parent_lineage'],
                                        'economic_parent_evidence_sha256': PARENT_EVIDENCE_SHA,
                                        'model_evidence_sha256': MODEL_SHA,
                                        'model_claim_id': received['reference']['claim_id'],
                                        'model_commit_seq': received['reference']['commit_seq'],
                                        'layout_derivation': trace}
            selection = {'status': request['context']['predecessor_state']}
            context = CS.compact_context(previous, selection, evidence, [], ROOT)
            baseline = S.compact_context(previous, selection, evidence, [], ROOT)
            fresh = copy.deepcopy(request)
            fresh['context'] = context
            fresh['context_sha256'] = S.digest(context)
            raw_ast = ast.parse(checked(HERE / 'research_development_supply.py').decode())
            gates = [n for n in ast.walk(raw_ast) if isinstance(n, ast.If) and n.lineno == 935]
            require(len(gates) == 1 and 'proposal_parent_mismatch' in ast.unparse(gates[0]), 'actual_supply_gate_source')
            gate = compile(ast.Module(body=gates, type_ignores=[]), str(HERE / 'research_development_supply.py'), 'exec')

            def supply_gate(req, prop):
                exec(gate, {'request': req, 'proposal': prop})

            parent = P.parent_context(ROOT, request, proposal, template)
            base_params = json.loads(checked(template['task']['path']))['params']
            material_policy = {**policy, 'created_at': request['created_at'],
                               'program_id': policy['policy_id'] + '-run-' + str(request['sequence']).zfill(2),
                               'research_root': str(ROOT), 'owner_allocation': {
                                   'path': str((proxy / 'allocation.json').relative_to(ROOT)),
                                   'sha256': sha(checked(proxy / 'allocation.json'))}}
            parent['evidence_refs'].append({'path': str(Path(received['reference']['path']).relative_to(ROOT)), 'sha256': MODEL_SHA})
            memory, output = {}, Path('/tmp/carver-r29-inert-' + str(os.getpid()))
            require(not output.exists(), 'inert_namespace_already_exists')

            def emit(target, body):
                key = str(Path(target).relative_to(output))
                require(key not in memory or memory[key] == body, 'memory_replay_conflict:' + key)
                require(sum(map(len, memory.values())) + len(body) <= 64 * 1024 * 1024, 'memory_output_budget')
                memory[key] = body

            real_emit = Z._immutable_file
            Z._immutable_file = emit

            def build(prop=proposal, par=parent):
                return Z.build_proposal_package(prop, template, material_policy, par, output)

            def case1():
                old_parent = __import__('research_development_publication').parent_context(ROOT, request, proposal, template)
                fail = rejected(lambda: Z._validate_parent_origin(old_parent, proposal, template, material_policy, base_params),
                                'parentless_mechanism_required')
                Z._validate_parent_origin(parent, proposal, template, material_policy, base_params)
                require(parent['parent_lineage'] == P_LINEAGE and parent['parent_candidate_ids'] == [params['candidate_id']]
                        and 'research_origin' not in parent, 'candidate_parent_binding')
                return {'R27_failure_reproduced': fail, 'candidate_actual_origin_validation': 'PASS'}

            def case2():
                compare = copy.deepcopy(context)
                compare['parent_lineage'] = baseline['parent_lineage']
                require(compare == baseline and context['parent_lineage'] == P_LINEAGE, 'compact_context_nonparent_change')
                require(context['independent_positive_claim'] is False and not context.get('review_settled'), 'context_independence')
                return {'only_context_delta': 'parent_lineage G(null) -> P', 'selection_status_source': 'frozen request; evidence_only runtime'}

            def case3():
                explicit = dict(proposal, parent_lineage=P_LINEAGE)
                supply_gate(fresh, explicit)
                p = P.parent_context(ROOT, fresh, explicit, template)
                p['evidence_refs'].append({'path': str(Path(received['reference']['path']).relative_to(ROOT)), 'sha256': MODEL_SHA})
                Z._validate_parent_origin(p, explicit, template, material_policy, base_params)
                memory.clear()
                package = build(explicit, p)
                frozen = rejected(lambda: supply_gate(request, explicit), 'proposal_parent_mismatch:' + P_LINEAGE)
                return {'fresh_explicit_P_both_gates': 'PASS', 'manifest_sha256': package['manifest_sha256'],
                        'frozen_null_context_not_rebound': frozen}

            def case4():
                legacy = dict(proposal, parent_lineage=params['parent_lineage'])
                supply_gate(request, legacy)
                require(P.parent_context(ROOT, request, legacy, template)['parent_lineage'] == P_LINEAGE, 'legacy_null_not_compatible')
                return {'actual_G': None, 'original_null_proposal_retained': True,
                        'nonnull_historical_G_dynamic_coverage': False}

            def case5():
                foreign = origin_params['semantic_lineage_sha256']
                require(foreign != P_LINEAGE, 'foreign_lineage_counterexample_missing')
                wrong = dict(proposal, parent_lineage=foreign)
                a = rejected(lambda: supply_gate(fresh, wrong), 'proposal_parent_mismatch:' + foreign)
                memory.clear()
                b = rejected(lambda: build(wrong), 'proposal_parent_mismatch')
                require(not memory, 'invalid_parent_emitted_files')
                return {'actual_template_foreign_lineage': foreign, 'supply': a, 'materializer': b}

            def case6():
                p = copy.deepcopy(parent)
                p['research_origin'] = params['source_provenance']['research_origin']
                return rejected(lambda: Z._validate_parent_origin(p, proposal, template, material_policy, base_params), 'parent_origin_conflict')

            def case7():
                p = dict(parent, parent_candidate_ids=[])
                return rejected(lambda: Z._validate_parent_origin(p, proposal, template, material_policy, base_params), 'parent_lineage_required')

            def case8():
                req = copy.deepcopy(request)
                req['context']['parent_evidence_refs'] = []
                return rejected(lambda: P.parent_context(ROOT, req, proposal, template), 'supply_parent_evidence_missing')

            def case9():
                req = copy.deepcopy(request)
                req['context']['parent_trial'] = request['task']['task_id']
                return rejected(lambda: P.parent_context(ROOT, req, proposal, template), 'supply_parent_trial_missing_or_ambiguous')

            origin_dir = ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-08/requests/001'
            origin_request = json.loads(checked(origin_dir / 'request.json', ORIGIN_REQUEST_SHA))
            origin_decision = json.loads(checked(origin_dir / 'decision.json'))
            require(origin_decision['source_reference']['sha256'] == ORIGIN_MODEL_SHA, 'historical_origin_model_pin')
            origin_ev = json.loads(checked(origin_decision['source_reference']['path'], ORIGIN_MODEL_SHA))
            origin_ev = origin_ev.get('evidence', origin_ev)
            require(origin_ev['task_id'] == origin_request['task']['task_id'], 'historical_model_task_identity')
            origin_prop = normalize_proposal(origin_ev['model_response'], prior_keys=set(), validate_dsl=D.validate_execution_contract,
                                            feature_scope=origin_request['context']['material_projection']['feature_scope'])
            origin_template = {k: {**v, 'path': str(ROOT / v['path']) if not Path(v['path']).is_absolute() else v['path']}
                               for k, v in json.loads(checked(origin_dir / 'materializer-template.json')).items()}
            origin_params = json.loads(checked(origin_template['task']['path'], origin_template['task']['sha256']))['params']
            origin_parent = P.parent_context(ROOT, origin_request, origin_prop, origin_template)

            def case10():
                Z._validate_parent_origin(origin_parent, origin_prop, origin_template, {'research_root': str(ROOT)}, origin_params)
                require(origin_parent['parent_lineage'] is None and origin_parent['parent_candidate_ids'] == []
                        and origin_parent['research_origin']['template_is_economic_parent'] is False, 'parentless_template_reclassified')
                return {'real_historical_request_sha256': ORIGIN_REQUEST_SHA, 'real_model_sha256': ORIGIN_MODEL_SHA,
                        'historical_template': 'exact task pin; origin validation only, not whole stale DSL template'}

            def case11():
                explicit = dict(origin_prop, parent_lineage=P_LINEAGE)
                a = rejected(lambda: P.parent_context(ROOT, origin_request, explicit, origin_template), 'supply_parentless_identity_conflict')
                req = copy.deepcopy(origin_request)
                req['context']['parent_lineage'] = P_LINEAGE
                b = rejected(lambda: P.parent_context(ROOT, req, origin_prop, origin_template), 'supply_parentless_identity_conflict')
                p = copy.deepcopy(origin_parent)
                p['research_origin']['context_sha256'] = MODEL_SHA
                c = rejected(lambda: Z._validate_parent_origin(p, origin_prop, origin_template, {'research_root': str(ROOT)}, origin_params), 'parentless_request_binding')
                p = copy.deepcopy(origin_parent)
                p['research_origin']['template_task_sha256'] = TASK_SHA
                d = rejected(lambda: Z._validate_parent_origin(p, origin_prop, origin_template, {'research_root': str(ROOT)}, origin_params), 'parentless_template_binding')
                return {'proposal_conflict': a, 'context_conflict': b, 'origin_context_binding': c, 'template_binding': d}

            def case12():
                before = copy.deepcopy((request, received, proposal, template, material_policy, parent))
                memory.clear()
                package = build()
                captured = dict(memory)
                replay = build()
                require(package == replay and memory == captured, 'full_memory_replay_changed')
                out_params = json.loads(memory[package['task']['path']])['params']
                require(out_params['parent_lineage'] == P_LINEAGE and out_params['independent_mechanism_increment'] is False
                        and out_params['experiment_type'] == 'PARAMETER' and out_params['sample_class'] == Z.SAMPLE
                        and out_params['source_provenance']['new_independent_evidence'] is False, 'output_independence_or_parent')
                costs = ['cashflow_evidence_contract', 'cost_model', 'stake_amount', 'leverage', 'timerange']
                expected_costs = {k: copy.deepcopy(base_params.get(k)) for k in costs}
                expected_costs['cashflow_evidence_contract']['preregistered_stress']['registration_id'] = package['candidate_id']
                require(all(out_params.get(k) == expected_costs[k] for k in costs), 'cost_or_window_changed')
                require(before == (request, received, proposal, template, material_policy, parent), 'in_memory_inputs_mutated')
                memory.clear()
                fail = rejected(lambda: build(dict(proposal, independent_mechanism_increment=True)), 'proposal_scope')
                require(not memory and not output.exists(), 'invalid_independence_emitted_files')
                result['materialization'] = {'manifest_sha256': package['manifest_sha256'], 'task_sha256': sha(captured[package['task']['path']]),
                                             'files': [{'path': p, 'sha256': sha(b), 'bytes': len(b)} for p, b in sorted(captured.items())],
                                             'adapter': 'only _immutable_file replaced by memory byte capture; no remote writes',
                                             'replay_same': True, 'cost_inputs': {k: out_params.get(k) for k in costs}}
                return {'complete_builder_and_replay': 'PASS', 'captured_files': len(captured),
                        'independence_True_rejected': fail, 'immutable_inputs_costs': True,
                        'sole_cost_contract_identity_rebind': 'preregistered_stress.registration_id -> actual generated candidate_id; numerical costs unchanged'}

            try:
                for name, callback in [('01_actual_R27_failure_candidate_fix', case1), ('02_compact_context_real_parent', case2),
                                       ('03_explicit_P_dual_gate_frozen_null', case3), ('04_actual_G_null_compatibility', case4),
                                       ('05_foreign_lineage_dual_rejection', case5), ('06_parent_origin_conflict', case6),
                                       ('07_missing_parent_candidates', case7), ('08_missing_parent_evidence', case8),
                                       ('09_missing_trial', case9), ('10_real_parentless_origin', case10),
                                       ('11_parentless_conflicts_origin_bindings', case11), ('12_full_inert_replay_costs_independence', case12)]:
                    run(name, callback, dynamic=True)
            finally:
                Z._immutable_file = real_emit
            result['findings'].append({'severity': 'P2', 'check': 'coverage_limits',
                                      'reason': 'Actual G is null: no nonnull historical G runtime case. Supply process only its exact AST parent gate, not observer/dispatch. Memory emitter does not test filesystem commit/crash recovery or signer qualification.'})
        except Exception as exc:
            result['findings'].append({'severity': 'P0' if isinstance(exc, BoundaryError) else 'P1',
                                      'check': 'actual_runtime_setup', 'exception': type(exc).__name__, 'reason': str(exc)[:800]})

    def unchanged():
        for p, pin in snapshots.items():
            require(sha(Path(p).read_bytes()) == pin, 'input_changed_during_evaluation:' + p)
        for name, module in sorted(sys.modules.items()):
            p = getattr(module, '__file__', None)
            if p and str(p).startswith(str(ROOT / '10_scripts') + '/') and str(p).endswith('.py'):
                dependency_reads[name] = {'path': str(p), 'sha256': sha(Path(p).read_bytes())}
        require(not denied, 'readonly_boundary_attempt:' + ','.join(denied))
        return {'immutable_files_rechecked': len(snapshots), 'denied_side_effects': denied}

    run('immutable_pins_after_and_boundary', unchanged)
    result['imported_source_inventory'] = dependency_reads
    result['production_observation_after'] = status()
    result['ended_at'] = stamp()
    result['elapsed_seconds'] = round(time.monotonic() - start, 3)
    result['dynamic_passes'] = sum(c['status'] == 'PASS' for c in result['dynamic_checks'])
    result['technical_checks_pass'] = (len(result['dynamic_checks']) == 12 and result['dynamic_passes'] == 12
                                        and all(c['status'] == 'PASS' for c in result['custody_checks'])
                                        and not any(f['severity'] in {'P0', 'P1'} for f in result['findings']))
    result['status'] = 'TECHNICAL_PASS_WITH_P2_LIMITS_NOT_ACCEPTANCE' if result['technical_checks_pass'] else 'FAIL_CLOSED'
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='Existing empty, private, actor-owned local directory; never a ledger/source directory')
    parser.add_argument('--actor', required=True, help='Executing reviewer identity; authorship stays Carver, not a signing credential')
    parser.add_argument('--hub-local', '--worker', dest='hub_local', action='store_true',
                        help='Hermes native Hub: isolated current-Python subprocess, no SSH/network; output only below exact 15_hub_acceptance qualification directory')
    args = parser.parse_args()
    require(re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', args.actor) is not None, 'actor_label')
    out = args.output
    require(out.is_absolute() and out.is_dir(), 'output_must_exist_and_be_absolute_directory')
    require(not any(p.is_symlink() for p in (out, *out.parents)), 'output_symlink')
    out = out.resolve()
    require(out.stat().st_uid == os.getuid() and out.stat().st_mode & 0o077 == 0, 'output_must_be_actor_owned_private_0700')
    require(not any(out.iterdir()), 'output_must_be_empty')
    own = Path(__file__).resolve().parent.parent
    hub_output = ROOT / '15_hub_acceptance/r29-independent-evaluator-qualification'
    if args.hub_local:
        require(ROOT.is_dir() and sys.version_info >= (3, 11), 'hub_local_requires_actual_ROOT_and_Python311')
        require(out == hub_output or out.is_relative_to(hub_output), 'hub_output_exact_qualification_scope')
    else:
        require(not out.is_relative_to(ROOT), 'SSH_output_must_be_local_not_Hub_ROOT')
    require(not out.is_relative_to(own) and not any(p in {'14_ledgers', '.ssh', '03_evidence'} for p in out.parts),
            'protected_output_surface')
    source = Path(__file__).read_bytes()
    custody = Path(__file__).with_name('EVALUATOR_CUSTODY.md').read_bytes()
    # The remote Python receives this exact evaluator over stdin, never a Hub file.
    payload = source + b'\nworker()\n'
    command = ([sys.executable, '-I', '-B', '-'] if args.hub_local else
               ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=15',
                'cloud-hub-01', '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -'])
    started = stamp()
    try:
        run = subprocess.run(command, input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, check=False)
        require(run.returncode == 0, 'readonly_transport_or_worker_exit:' + str(run.returncode))
        require(len(run.stdout) < 4 * 1024 * 1024, 'worker_output_budget')
        result = json.loads(run.stdout)
    except Exception as exc:
        result = {'schema': 'carver_independent_r29v2_evaluation_v1', 'author': 'Carver', 'status': 'FAIL_CLOSED',
                  'technical_checks_pass': False, 'started_at': started, 'ended_at': stamp(), 'signed': False,
                  'acceptance_issued': False, 'deployment_authorized': False,
                  'findings': [{'severity': 'P1', 'check': 'transport', 'exception': type(exc).__name__, 'reason': str(exc)[:800]}]}
    result['custody'] = {'author': 'Carver independent review context', 'executing_actor': args.actor,
                         'evaluator_sha256': sha(source), 'custody_document_sha256': sha(custody),
                         'invocation_output': str(out), 'actor_uid': os.getuid(),
                         'transport': 'HUB_LOCAL_ISOLATED_CHILD_NO_NETWORK' if args.hub_local else 'SSH_READONLY_WORKER',
                         'authority': 'TECHNICAL_ONLY_NO_SIGNER_NO_DEPLOY'}
    body = json.dumps(result, indent=2, ensure_ascii=True, sort_keys=True).encode() + b'\n'
    artifacts = [('result.json', body), ('result.sha256', (sha(body) + '  result.json\n').encode())]
    for level in ('P0', 'P1', 'P2'):
        findings = [f for f in result['findings'] if f['severity'] == level]
        if level == 'P0':
            boundary_checked = any(c['id'] == 'immutable_pins_after_and_boundary' and c['status'] == 'PASS'
                                   for c in result.get('custody_checks', []))
            level_status = 'FAIL' if findings else 'PASS_BOUNDED_READONLY_CHECK' if boundary_checked else 'NOT_ASSESSED'
        elif level == 'P1':
            level_status = 'PASS_BOUNDED_TECHNICAL_CHECKS' if result['technical_checks_pass'] else 'FAIL_OR_INCOMPLETE'
        else:
            level_status = 'RESIDUAL_RISK' if findings else 'NOT_ASSESSED'
        evidence = {'schema': 'carver_technical_level_evidence_v1', 'level': level, 'status': level_status,
                    'signed': False, 'acceptance_issued': False, 'result_reference': {'path': 'result.json', 'sha256': sha(body)},
                    'custody': result['custody'], 'findings': findings,
                    'actual_bindings': result.get('actual_bindings'),
                    'coverage_reference': 'EVALUATOR_CUSTODY.md; source hash in custody',
                    'custody_checks': result.get('custody_checks', []),
                    'dynamic_checks': result.get('dynamic_checks', []) if level == 'P1' else [],
                    'production_observation_after': result.get('production_observation_after')}
        artifacts.append((level.lower() + '.json', json.dumps(evidence, indent=2, sort_keys=True).encode() + b'\n'))
    for name, data in artifacts:
        fd = os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
    print(json.dumps({'status': result['status'], 'dynamic_passes': result.get('dynamic_passes', 0),
                      'findings': result['findings'], 'output': str(out), 'signed': False}, ensure_ascii=True))
    return 0 if result['technical_checks_pass'] else 1


if __name__ == '__main__' and globals().get('__file__') != '<stdin>':
    sys.exit(main())
