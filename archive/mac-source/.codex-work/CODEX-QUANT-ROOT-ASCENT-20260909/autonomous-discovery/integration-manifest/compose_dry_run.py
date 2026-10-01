#!/usr/bin/env python3
"""Compose existing reviewed patches in OWN staging only; never deploy or pin policy."""
import argparse
import ast
import base64
import difflib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
AUTO = BASE.parent
MISSION = AUTO.parent
MAIN = MISSION / 'candidate'
CAP = AUTO / 'capacity-followup'
PROGRAM = '11_packages/research_programs/carry-cashflow-development-20260909-v6/program.json'
PROGRAM_SHA = '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79'
SEED = '11_packages/research_programs/carry-cashflow-development-20260909-v6/baseline.task.json'
SEED_SHA = '722ce4a30a5791d4329dac7924728e00f06d23fb872abfb36345b8c825750ba1'
RUNTIME = '09_configs/research_program_runtime_bindings_v1.json'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def emit(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + '\n')


def collect_v6():
    # Only two exact preregistered development declarations and an optional
    # execution-binding config; no evidence bodies, source archives or auth files.
    remote = ('import pathlib,json,hashlib,base64; r=pathlib.Path("/opt/quant-fabric"); '
              'names=' + repr([PROGRAM, SEED, RUNTIME]) + '; out={}; '
              '\nfor name in names:\n p=r/name\n if not p.exists():\n  out[name]=None; continue\n'
              ' if p.is_symlink() or p.stat().st_size>1048576: raise ValueError("bounded_regular_file")\n'
              ' raw=p.read_bytes(); out[name]={"sha256":hashlib.sha256(raw).hexdigest(),'
              '"base64":base64.b64encode(raw).decode()}\nprint(json.dumps(out))')
    import shlex
    proc = subprocess.run(['ssh', '-i', str(Path.home()/'.ssh/aliyun_cloud_hub_01'),
        '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', 'root@47.239.19.85',
        'python3 -c ' + shlex.quote(remote)], capture_output=True, text=True, timeout=45, check=True)
    packet = json.loads(proc.stdout)
    for name, expected in ((PROGRAM, PROGRAM_SHA), (SEED, SEED_SHA)):
        raw = base64.b64decode(packet[name]['base64'], validate=True)
        if sha(raw) != expected or packet[name]['sha256'] != expected:
            raise ValueError('preregistered_source_changed:' + name)
    for name, item in packet.items():
        if item is None:
            continue
        raw = base64.b64decode(item['base64'], validate=True)
        if sha(raw) != item['sha256']:
            raise ValueError('snapshot_packet_hash')
        path = BASE/'observed'/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    emit(BASE/'observed/READONLY_RECEIPT.json', {
        'at': datetime.now(timezone.utc).isoformat(), 'host': 'root@47.239.19.85',
        'files': {k: v['sha256'] if v else None for k, v in packet.items()},
        'live_writes': 0, 'results_read': 0, 'credentials_read': 0,
        'runtime_config_absence_is_observation_not_future_authorization': True})


def compose():
    root = BASE/'composed'
    root.mkdir(exist_ok=True)
    scripts = root/'10_scripts'
    scripts.mkdir(exist_ok=True)
    sources = {p.name: p for p in (AUTO/'source').glob('*.py')}
    # Current Main bytes always take precedence over historical native snapshots.
    sources.update({p.name: p for p in MAIN.glob('*.py')})
    for name in ('research_governance_consumer.py', 'governance_observer_receiver.py', 'hermes_review_once.py'):
        sources[name] = MISSION/'governance-consumer'/name
    for name in ('capacity_guard.py', 'observer_knowledge_projection.py', 'research_supply_starvation_detector.py'):
        sources[name] = MISSION/'support-integration/stage/10_scripts'/name
    observed, operations = {}, []
    for name, path in sorted(sources.items()):
        raw = path.read_bytes()
        compile(raw, name, 'exec')
        (scripts/name).write_bytes(raw)
        baseline = BASE/'baseline/10_scripts'/name
        baseline.parent.mkdir(parents=True, exist_ok=True)
        baseline.write_bytes(raw)
        observed[name] = {'source_path': str(path.relative_to(MISSION)), 'source_sha256': sha(raw),
                          'Main_current': path.parent == MAIN, 'final_pin': False}

    def patch(path, strip=1, label=None):
        before = {p.name: sha(p.read_bytes()) for p in scripts.glob('*.py')}
        proc = subprocess.run(['patch', '--batch', '--forward', '--fuzz=0', '-p'+str(strip), '-i', str(path)],
                              cwd=scripts, capture_output=True, text=True, timeout=20)
        if proc.returncode:
            raise ValueError('composition_patch_failed:' + str(path) + ':' + proc.stdout + proc.stderr)
        after = {p.name: sha(p.read_bytes()) for p in scripts.glob('*.py')}
        operations.append({'order': len(operations)+1, 'operation': 'APPLY_EXISTING_PATCH',
            'label': label or path.name, 'path': str(path.relative_to(MISSION)),
            'sha256': sha(path.read_bytes()), 'strip': strip,
            'changed_files': {n: {'before_sha256': before[n], 'after_sha256': after[n]}
                              for n in before if before[n] != after[n]}, 'patch_output': proc.stdout.strip()})

    def add(path):
        target = scripts/path.name
        if target.exists():
            previous_path = BASE/'INTEGRATION_MANIFEST.template.json'
            previous = json.loads(previous_path.read_text()) if previous_path.exists() else {}
            expected = previous.get('files', {}).get(path.name, {}).get('composed_sha256')
            if sha(target.read_bytes()) not in {expected, sha(path.read_bytes())}:
                raise ValueError('generated_module_changed_outside_composition:' + path.name)
        shutil.copy2(path, target)
        operations.append({'order': len(operations)+1, 'operation': 'ADD_SIDECAR_MODULE',
                           'source_path': str(path.relative_to(MISSION)), 'sha256': sha(path.read_bytes()),
                           'target': '10_scripts/'+path.name})

    # Classic current-program result receipt consumption is distinct from the
    # autonomous frontend hook. Keep BOTH; the receiver yields to the frontend later.
    patch(MISSION/'governance-consumer/observer_candidate_bridge.py.patch', 2, 'classic_governance_receiver')
    spec = importlib.util.spec_from_file_location('existing_hook_rebase', AUTO/'finalize_handoff.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    owner_patch = []
    for name in ('observer_candidate_bridge.py', 'safe_task_ingestion.py'):
        before = (scripts/name).read_text()
        after = helper.rebase(before, (AUTO/'candidate'/name).read_text(), name)
        owner_patch.append(''.join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                            fromfile='a/'+name, tofile='b/'+name)))
    staged_patch = BASE/'autonomous-main-hooks.current.patch'
    staged_patch.write_text(''.join(owner_patch))
    patch(staged_patch, label='autonomous_governance_owner_hooks_rebased_to_current_Main')
    for name in ('research_data_time_contract.py', 'deterministic_validator_metadata_artifact_producer.py',
                 'research_artifact_revision_producer.py', 'hypothesis_execution_gate.py',
                 'research_governance_consumer.py', 'governance_observer_receiver.py',
                 'research_opportunity_compiler.py', 'strategy_family_proposer.py',
                 'strategy_research_frontend.py', 'strategy_family_candidate_engine.py'):
        patch(AUTO/'release/patches'/(name+'.patch'))
    for name in ('autonomous_development.py', 'autonomous_result_reader.py', 'dsl_runtime_check.py'):
        add(AUTO/'candidate'/name)
    add(CAP/'candidate/autonomous_development_capacity.py')
    patch(CAP/'native-capacity-hooks.patch')
    patch(CAP/'observer-capacity-only.patch')

    for name, value in observed.items():
        if sha((MISSION/value['source_path']).read_bytes()) != value['source_sha256']:
            raise ValueError('Main_or_native_source_changed_during_composition:' + name)
    if {p.name for p in MAIN.glob('*.py')} != {n for n, v in observed.items() if v['Main_current']}:
        raise ValueError('Main_file_set_changed_during_composition')
    files = {}
    for path in sorted(scripts.glob('*.py')):
        compile(path.read_bytes(), path.name, 'exec')
        imports = set()
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split('.')[0])
            elif isinstance(node, ast.Import):
                imports.update(a.name.split('.')[0] for a in node.names)
        files[path.name] = {'composed_sha256': sha(path.read_bytes()), **observed.get(path.name, {}),
                            'local_dependencies_present': sorted(n+'.py' for n in imports if (scripts/(n+'.py')).exists()),
                            'imports_not_in_composed_scripts': sorted(n for n in imports
                                if n not in sys.stdlib_module_names and not (scripts/(n+'.py')).exists())}
    program = json.loads((BASE/'observed'/PROGRAM).read_bytes())
    task = json.loads((BASE/'observed'/SEED).read_bytes())
    assert sha((BASE/'observed'/PROGRAM).read_bytes()) == PROGRAM_SHA
    assert sha((BASE/'observed'/SEED).read_bytes()) == SEED_SHA
    assert task['task_type'] == 'freqtrade_min_backtest' and task['params']['candidate_stage'] == 'discovery'
    trial = next(t for t in program['trials'] if t['trial_id'] == 'baseline')
    assert trial['task_payload_path'] == SEED and trial['task_payload_sha256'] == SEED_SHA
    seed = {'task_id': task['task_id'], 'task_type': task['task_type'], 'trial_id': 'baseline',
        'program_id': program['program_id'], 'program_sha256': PROGRAM_SHA,
        'declaration_reference': {'path': SEED, 'sha256': SEED_SHA},
        'declared_worker': task['require_worker_version'], 'depends_on': trial['depends_on'],
        'timerange': task['params']['timerange'], 'result_verified': False,
        'preregistration_before_result_allowed': True, 'new_execution_authorized': False,
        'runtime_envelope_status': 'RECHECK_FINAL_MAIN_RUNTIME_BINDING_BEFORE_ENABLING',
        'maintenance_seed_adapter': False}
    emit(BASE/'KNOWN_ORDINARY_SEED.json', seed)
    policy = json.loads((CAP/'policy.capacity.template.json').read_text())
    policy.update(enabled=False, code_sha256={}, main_controller_pins={},
        seed_tasks=[seed['declaration_reference']], integration_status='DISABLED_TEMPLATE_AWAIT_BOOLE_FINAL_MAIN_COMPOSITION')
    policy['integration_observation'] = {'final_pins': False, 'ordinary_seed_declaration_only': seed,
        'runtime_envelope_derivation_required_if_Main_binding_applies': True, 'economic_result_claimed': False}
    emit(root/'09_configs/autonomous_development_v1.json', policy)
    emit(root/'09_configs/research_governance_consumer_v1.json', {
        'schema_version': 'research_governance_consumer_v1', 'enabled': False,
        'controller_sha256': None, 'controller_dependencies': {}, 'typed_compiler_sha256': None,
        'proposal_receiver': 'observer_candidate_bridge', 'proposal_owner_sources': {},
        'program_bindings': [{'program_id': program['program_id'], 'program_sha256': PROGRAM_SHA,
                             'proposal_scope': 'FROZEN_TRIAL_REFERENCES_ONLY'}],
        'staging_status': 'DISABLED_TEMPLATE_AWAIT_BOOLE_FINAL_MAIN_COMPOSITION'})
    manifest = {'schema_version': 'autonomous_integration_manifest_template_v1',
        'status': 'DRY_RUN_COMPOSED_NOT_FINAL_PINNED_NOT_DEPLOYED',
        'observed_at': datetime.now(timezone.utc).isoformat(), 'patch_order': operations,
        'files': files, 'known_ordinary_seed': seed, 'controller_acceptance': 'PENDING_BOOLE',
        'policy_enabled': False, 'live_writes': 0, 'Main_writes': 0, 'model_calls': 0,
        'origin_preregistered_semantic_changes': 0,
        'dependencies_missing_from_local_copy': sorted(set(n for f in files.values() for n in f['imports_not_in_composed_scripts'])),
        'requirements_document': 'RECEIPT_REQUIREMENTS.md',
        'ordered_integration_handoff': 'HANDOFF.md',
        'next_step': 'After Boole freeze, refresh current Main snapshot, repeat composition and full-target dependency binding; compare final destination before Main CAS.'}
    emit(BASE/'INTEGRATION_MANIFEST.template.json', manifest)
    print(json.dumps({'status': manifest['status'], 'operations': len(operations), 'composed_files': len(files),
                      'seed': task['task_id'], 'policies_enabled': False}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--collect-v6', action='store_true')
    args = parser.parse_args()
    if args.collect_v6:
        collect_v6()
    compose()
