"""Independent R35 readback, standard library only, bounded stdout, no signing.

Run on Hub using its Python 3.11 with -I -B and source delivered over stdin.
No uploads/output directories, DB connections, subprocesses or network calls.
--self-test uses synthetic small fixtures; it is not production acceptance.
"""
import argparse
import ast
import builtins
import copy
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import resource
import signal
import sys
import time
import types

ROOT = Path('/opt/quant-fabric')
EXPR = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
HERE = EXPR / 'predecessor-source-r35'
RUNTIME_SHA = '88564e9a3af6425e125b06c7517dc7390c34ba3419732dc2fc4fd003e3aa91bb'
DEPLOY_SHA = '1037a6f7fdc4c567e55bbed030a6957029b671c087f5826fcc742acbca8a68c5'
QUAL_SHA = 'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0'
ACTOR_SHA = 'f57a5393ce3fa56896af43d7f0d702e67cb4378af7fadb7e6c7d023b5cdcb323'
SIGNATURE_SHA = '62e0b69731c627843ac9e6fce902dfd9d9f0360704fe9081ab0938b02c2c2cad'
REGISTRY_EVENT_SHA = '964d0bb33bff04d4f6e01eaa7cf76b28e274e59eadf69aaf5e3305d9e5b00d2e'
POINTER_SHA = '5a2371b2c812a556b0b2838124d00ede790f533cab059806ec2e48a88624ca34'
F_NAME = 'research_development_finite_allocation.py'
F_SHA = 'faea522e5393ae78e0b8eb7d8b0fd577bce411063dcef6cd588c48259a78238c'
PROGRAM = ROOT / '11_packages/research_programs/economic-loop-c01-finite-governed-successor-10-run-02/active-program.json'
PROGRAM_SHA = '3b90634eb12dbfd0a4f5ff6a3bbe3dd5f99bf3deeafa45cb3a5327b134d306f2'
DISPOSITION_SHA = 'd502d4e7e7305997d2cfbd37eb0f7bab54ffd2a0f48991646b874681a974eb30'
SERVICES = {'cloud-hub-api.service', 'cloud-hub-api-tls.service', 'quant-fabric-self-operating-daemon.service'}
LIMIT = 2 * 1024 * 1024
STDOUT_LIMIT = 128 * 1024
START = time.monotonic()
CACHE = {}
INVENTORY = {}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def typed_fields(value, expected):
    for key, want in expected.items():
        require(key in value and type(value[key]) is type(want) and value[key] == want,
                'typed_field:' + key)


def safe_relative(name):
    require(isinstance(name, str) and name and '\\' not in name, 'relative_path_type')
    p = Path(name)
    require(not p.is_absolute() and '..' not in p.parts and str(p) == name, 'relative_scope')
    return p


def raw(path, expected=None, refresh=False):
    path = Path(path)
    require(time.monotonic() - START < 90, 'time_budget_90s')
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_file:' + str(path))
    if refresh or path not in CACHE:
        with path.open('rb') as stream:
            data = stream.read(LIMIT + 1)
        require(len(data) <= LIMIT, 'input_2MiB:' + str(path))
        CACHE[path] = data
        INVENTORY[str(path)] = {'bytes': len(data), 'sha256': sha(data)}
    data = CACHE[path]
    require(expected is None or sha(data) == expected, 'hash:' + str(path))
    return data


def doc(path, expected=None, refresh=False):
    return json.loads(raw(path, expected, refresh))


def bound(ref, base=ROOT):
    data = raw(base / safe_relative(ref['path']), ref['sha256'])
    if 'bytes' in ref:
        require(type(ref['bytes']) is int and len(data) == ref['bytes'], 'reference_size')
    return data


def unique_refs(rows, count):
    require(isinstance(rows, list) and len(rows) == count, 'exact_reference_count')
    refs = {}
    for row in rows:
        safe_relative(row['path'])
        require(row['path'] not in refs and type(row.get('bytes')) is int
                and 0 <= row['bytes'] <= LIMIT, 'unique_bounded_ref')
        refs[row['path']] = row
    return refs


def one_delta(before, after):
    require(len(before) == len(after) == 24 and set(before) == set(after), 'same_current24')
    require({name for name in before if before[name] != after[name]} == {F_NAME}
            and after[F_NAME] == F_SHA, 'one_source_F_only')


def guard(event, args):
    if event == 'open':
        require(not (args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)), 'readOnly_open')
        if isinstance(args[0], (str, bytes, os.PathLike)):
            name = os.fsdecode(args[0])
            require(not name.endswith(('.sqlite', '.sqlite3', '.db', '-wal', '-shm')), 'no_database_files')
            p = Path(name)
            if p.is_file() and name != str(ROOT / '14_ledgers/canonical_delivery_registry.jsonl'):
                require(p.stat().st_size <= LIMIT, 'audit_input_2MiB')
    if event.startswith(('sqlite3.', 'socket.', 'subprocess.', 'ctypes.')) or event in {
        'os.system', 'os.posix_spawn', 'os.fork', 'os.exec', 'os.remove', 'os.rename',
        'os.rmdir', 'os.mkdir', 'os.link', 'os.symlink', 'os.truncate', 'os.chmod',
        'os.chown', 'os.utime', 'os.kill', 'shutil.copyfile', 'shutil.rmtree',
    }:
        raise PermissionError('readOnly_forbidden:' + event)


def fixed_module(path, pin, name, active=None):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    if active is not None:
        def original_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == 'active_root_contract' and level == 0:
                return active
            return builtins.__import__(name, globals, locals, fromlist, level)
        module.__dict__['__builtins__'] = dict(vars(builtins), __import__=original_import)
    exec(compile(raw(path, pin), str(path), 'exec', dont_inherit=True), module.__dict__)
    return module


def registry_tail(manifest_path, expected_event):
    path = ROOT / '14_ledgers/canonical_delivery_registry.jsonl'
    require(path.resolve() == path and path.is_file(), 'physical_registry_ledger')
    with path.open('rb') as stream:
        size = os.fstat(stream.fileno()).st_size
        offset = max(0, size - LIMIT)
        stream.seek(offset)
        data = stream.read(min(size, LIMIT))
    require(len(data) == min(size, LIMIT) and data.endswith(b'\n'), 'registry_tail_complete_lines')
    if offset:
        data = data.split(b'\n', 1)[1]
    relevant, matches = [], []
    for line in data.splitlines():
        require(len(line) <= 262144, 'registry_line_256KiB')
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get('manifest_path') == str(manifest_path):
            relevant.append(row)
        if row.get('event_id') == expected_event['event_id']:
            matches.append(row)
    require(matches == [expected_event] and relevant and relevant[-1] == expected_event,
            'latest_R35_event_in_tail')
    return {'ledger_bytes_at_open': size, 'tail_offset': offset, 'tail_read_bytes': min(size, LIMIT),
            'retained_complete_tail_sha256': sha(data), 'R35_rows_in_tail': len(relevant),
            'whole_ledger_scanned': offset == 0, 'global_event_uniqueness_proven': offset == 0}


def process_rows():
    rows = {}
    entries = list(Path('/proc').iterdir())
    require(len(entries) <= 4096, 'proc_inventory_bound')
    for p in entries:
        if not p.name.isdigit():
            continue
        try:
            with (p / 'cmdline').open('rb') as stream:
                data = stream.read(16385)
            require(len(data) <= 16384, 'proc_cmdline_bound')
            if str(ROOT / '10_scripts/research_consumer_bootstrap.py').encode() not in data:
                continue
            cgroup = raw(p / 'cgroup', refresh=True).decode()
            service = next((s for s in SERVICES if '/' + s in cgroup), None)
            if not service:
                continue
            require(service not in rows, 'unique_service_bootstrap')
            argv = data.decode().rstrip('\0').split('\0')
            stat = raw(p / 'stat', refresh=True).decode().rsplit(')', 1)[1].split()
            require(stat[0] != 'Z', 'service_process_not_zombie')
            rows[service] = {'pid': int(p.name), 'start_ticks': stat[19], 'process_state': stat[0],
                             'argv': argv, 'cgroup': cgroup.strip()}
        except (FileNotFoundError, ProcessLookupError):
            continue
    require(set(rows) == SERVICES, 'three_service_bootstrap_processes')
    return rows


def extracted_function(source, name):
    tree = ast.parse(source)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    require(len(nodes) == 1, 'exact_function:' + name)
    return nodes[0], ast.get_source_segment(source.decode() if isinstance(source, bytes) else source, nodes[0])


def self_test(source):
    tests = []
    def reject(name, fn):
        try:
            fn()
        except (ValueError, PermissionError):
            tests.append(name)
        else:
            raise AssertionError('must_reject:' + name)
    reject('typed_false_rejects_zero', lambda: typed_fields({'dispatch': 0}, {'dispatch': False}))
    reject('typed_zero_rejects_false', lambda: typed_fields({'model_calls': False}, {'model_calls': 0}))
    for name in ('../escape', '/absolute', 'a/../../escape', 'a//b', 'a\\b'):
        reject('unsafe_path:' + name, lambda n=name: safe_relative(n))
    reject('duplicate_refs', lambda: unique_refs([{'path': 'x', 'sha256': 'x', 'bytes': 1}] * 2, 2))
    before = {str(i): 'a' for i in range(23)} | {F_NAME: 'old'}
    after = dict(before, **{F_NAME: F_SHA})
    one_delta(before, after)
    tests.append('one_F_delta_accepts')
    reject('two_source_delta', lambda: one_delta(before, dict(after, **{'0': 'changed'})))
    reject('readOnly_open', lambda: open('/tmp/R35-must-not-create', 'wb'))
    reject('no_subprocess', lambda: sys.audit('subprocess.Popen', 'false', ['false'], None, None))
    reject('no_DB', lambda: sys.audit('sqlite3.connect', '/tmp/R35-must-not-open.db'))
    reject('no_network', lambda: sys.audit('socket.connect', None, ('127.0.0.1', 1)))
    tests.extend(F_fixture_tests())
    return {'status': 'SELF_TEST_PASS', 'evaluator_sha256': sha(source), 'tests': tests,
            'production_read_or_acceptance': False, 'count': len(tests)}


def F_fixture_tests():
    # Execute the exact pinned function body, with explicit synthetic IO deps.
    path = HERE / F_NAME if sys.platform == 'linux' else Path(__file__).absolute().parent / F_NAME
    source = raw(path, F_SHA)
    node, _ = extracted_function(source, 'settled_predecessor')
    base = Path('/__R35_synthetic_no_files__/policy')
    ref = {'path': str(base / 'policy.json'), 'sha256': 'fixture'}
    policy = {'budget': {'max_proposals': 1, 'max_economic_executions': 1},
              'canonical_floor': 0, 'expires_at': '2000-01-01T00:00:00+00:00'}
    registry = {'development_supply': {'enabled': True, **ref, 'initial_material': {'fixture': True}}}
    fixture = {'rows': [], 'received': {}, 'derived': {}, 'flags': []}
    def validate(task, root, **flags):
        fixture['flags'].append(flags)
    supply = types.SimpleNamespace(rounds_at=lambda root, p: copy.deepcopy(fixture['rows']),
        validate_request=validate, canonical_request=lambda *a: {},
        received_proposal=lambda *a: copy.deepcopy(fixture['received']),
        visible_publication_for_recovery=lambda *a: False)
    layout_ref = {'sha256': 'fixture-layout'}
    layout = {'original_decision': {'fixture': 'original'}}
    layout_module = types.SimpleNamespace(qualification=lambda *a: (layout_ref, layout),
        model_for_round=lambda *a: copy.deepcopy(fixture['derived']))
    def fixture_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == 'research_development_supply':
            return supply
        if name == 'research_proposal_layout_resume':
            return layout_module
        raise AssertionError('unexpected_fixture_import:' + name)
    ns = {'__builtins__': dict(vars(builtins), __import__=fixture_import), 'require': require,
          'old07': lambda *a: {'fixture': 'other'}, 'object_ref': lambda *a: policy,
          'directory': lambda *a: base, 'verify_policy': lambda *a, **k: None,
          'legacy': types.SimpleNamespace(decode=lambda a: a),
          'versions': types.SimpleNamespace(raw_file=lambda *a, **k: {'initial_material_reference': {'fixture': True}}),
          'physical': lambda root, p: p, 'TERMINALS': {'EXECUTION_FAILURE', 'HONEST_ABSTAIN', 'PROPOSAL_REJECTED'},
          'datetime': dt.datetime, 'timezone': dt.timezone, 'timestamp': dt.datetime.fromisoformat}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<exact-pinned-F-fixture>', 'exec'), ns)
    fn = ns['settled_predecessor']
    row = {'directory': base / 'requests/001', 'sequence': 1,
           'request': {'task': {'task_id': 'fixture'}},
           'decision': {'status': 'EXECUTION_FAILURE', 'source_reference': {'path': 'original', 'sha256': 'fixture'}}}
    fixture['rows'] = [row]
    fixture['received'] = {'status': 'HONEST_ABSTAIN', 'reference': dict(row['decision']['source_reference'],
        abstention_proof={'contract': 'verified_null_execution_abstention_v1'})}
    fn(ROOT, ref, registry)
    require(fixture['flags'] == [{'for_admission': False, 'allow_resolved': True}], 'fixture_archival_flags')
    passed = ['exact_F_abstention_normalization_preserves_original_reference', 'exact_F_archival_flags']
    def rejected(name):
        try:
            fn(ROOT, ref, registry)
        except ValueError:
            passed.append(name)
        else:
            raise AssertionError('must_reject:' + name)
    fixture['received']['reference']['sha256'] = 'tampered'
    rejected('exact_F_tampered_custody_rejected')
    fixture['received']['reference']['sha256'] = 'fixture'
    fixture['received']['reference']['abstention_proof']['contract'] = 'wrong-contract'
    rejected('exact_F_unknown_abstention_proof_not_stripped')
    fixture['rows'][0]['directory'] = base / 'requests/001/corrections/layout-v1/fixture-layout'
    fixture['rows'][0]['correction_origin'] = layout['original_decision']
    fixture['rows'][0]['decision'] = {'status': 'PROPOSAL_REJECTED', 'source_reference': {'path': 'derived', 'sha256': 'derived-fixture'}}
    fixture['derived'] = {'status': 'RECEIVED', 'reference': {'path': 'derived', 'sha256': 'derived-fixture'}}
    fn(ROOT, ref, registry)
    passed.append('exact_F_correction_uses_derived_custody')
    fixture['rows'][0]['correction_origin'] = {'fixture': 'tampered'}
    rejected('exact_F_wrong_correction_origin_rejected')
    return passed


def main(source):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if sys.platform == 'linux':
        resource.setrlimit(resource.RLIMIT_AS, (384 * 1024 * 1024, 384 * 1024 * 1024))
    signal.alarm(90)
    sys.dont_write_bytecode = True
    sys.addaudithook(guard)
    if args.self_test:
        print(json.dumps(self_test(source), sort_keys=True))
        return 0
    require(sys.platform == 'linux' and os.uname().nodename == 'cloud-hub-01', 'Hub_only_identity')
    result = {'schema_version': 'independent_R35_readOnly_review_v1', 'scope': 'R35_only',
              'formalAcceptance': False, 'Hermes_signature_created': False,
              'started_at': utc(), 'evaluator_sha256': sha(source),
              'identity': {'hostname': os.uname().nodename, 'uid': os.geteuid(), 'pid': os.getpid(),
                           'python': sys.version, 'executable': sys.executable,
                           'isolated': sys.flags.isolated, 'dont_write_bytecode': sys.dont_write_bytecode},
              'fixed_inputs': {'runtime': RUNTIME_SHA, 'deployment': DEPLOY_SHA,
                               'qualified_source': QUAL_SHA, 'accepted_actor': ACTOR_SHA}, 'checks': {}}
    state = {}
    def check(name, fn):
        try:
            detail = fn()
            result['checks'][name] = {'status': 'PASS', 'details': detail}
        except Exception as exc:
            result['checks'][name] = {'status': 'FAIL', 'error': type(exc).__name__ + ':' + str(exc)}

    def custody():
        m = doc(HERE / 'runtime-review/manifest.json', RUNTIME_SHA)
        q = doc(HERE / 'review/manifest.json', QUAL_SHA)
        dep = doc(HERE / 'review/deployment.json', DEPLOY_SHA)
        refs = unique_refs(m['files'], 37)
        qrefs = unique_refs(q['files'], 35)
        for ref in m['files']:
            bound(ref)
        require(all(refs.get(k) == v for k, v in qrefs.items()), 'qualified35_preserved')
        added = set(refs) - set(qrefs)
        require(added == {m['deployment']['path'], m['actual_probe']['path']}, 'exact_two_runtime_refs_added')
        allowed = {'manifest_id', 'qualification', 'deployment', 'actual_probe', 'historical_runtime_probe_passed',
                   'current_deployment_state', 'requires_final_deployment_receipt_identity', 'deployment_helper_revision', 'files'}
        require(set(m) - set(q) <= allowed and set(q) - set(m) <= {'candidate_deployed'}, 'runtime_fields_only')
        require(all(m[k] == v for k, v in q.items() if k not in allowed | {'candidate_deployed'}), 'signed_source_semantics_preserved')
        require(m['qualification'] == dep['qualification'] and m['qualification']['sha256'] == ACTOR_SHA
                and m['deployment']['sha256'] == DEPLOY_SHA and dep['manifest']['sha256'] == QUAL_SHA
                and m['actual_probe'] == dep['probe'], 'deployment_source_actor_probe_binding')
        typed_fields(dep, {'status': 'DEPLOYMENT_ATTEMPT_RUNTIME_CHECKS_PASSED', 'changed_source_count': 1,
                          'launcher_count': 4, 'historical_observation_only': True,
                          'requires_current_pointer_and_pins': True, 'database_restored': False,
                          'manual_dispatch': False, 'model_calls': 0})
        typed_fields(m, {'changed_source_count': 1, 'current_deployment_state': 'REQUIRES_LIVE_AUTHORITY_CHECK',
                        'new_allocation': False, 'new_model_proposals': 0, 'economic_promotion': False,
                        'economic_result': None, 'requires_final_deployment_receipt_identity': True})
        require('candidate_deployed' not in m, 'no_historical_current_authority')
        one_delta(m['original_source_pins'], m['consumer_migration_scope']['replacement_source_pins'])
        state.update(m=m, q=q, dep=dep)
        return {'runtime_refs': 37, 'qualified_refs': 35, 'changed_source': F_NAME,
                'deployment_at': dep['at'], 'historical_receipt_is_not_current_authority': True}

    def authority():
        m = state['m']
        actor = json.loads(bound(m['qualification']))
        require(actor['signature']['sha256'] == SIGNATURE_SHA and actor['registry_readback']['sha256'] == REGISTRY_EVENT_SHA, 'fixed_original_signature_event')
        signature_path = ROOT / safe_relative(actor['signature']['path'])
        require(signature_path.parent == ROOT / '15_hub_acceptance', 'original_authority_directory')
        sig = json.loads(bound(actor['signature']))
        event = json.loads(bound(actor['registry_readback']))
        active = fixed_module(ROOT / '10_scripts/active_root_contract.py',
                              'd6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68', 'R35_original_root_reader')
        registry = fixed_module(ROOT / '10_scripts/canonical_delivery_registry.py',
                                'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff', 'R35_original_verifier', active)
        require(registry.ROOT == ROOT, 'original_verifier_root')
        require(not registry.acceptance_contract_errors(sig), 'original_signature_contract_or_HMAC_invalid')
        identity = registry.manifest_identity(HERE / 'review/manifest.json', root_binding=registry.root_sha256())
        require(all(sig[k] == event[k] == v for k, v in identity.items()), 'signed_current_root_source_identity')
        require(sig['manifest_sha256'] == QUAL_SHA and sig['reviewed_by'] == 'cloud-hub-01 / Hermes', 'existing_Hermes_source_signature')
        typed_fields(event, {'canonical_accepted': True, 'canonical_revalidation_required': False,
                            'event_type': 'CANONICAL_ACCEPTED', 'status': 'CANONICAL_ACCEPTED',
                            'source': 'signed_hub_acceptance_v3'})
        require(event['acceptance_evidence_path'] == str(signature_path)
                and event['acceptance_evidence_sha256'] == SIGNATURE_SHA
                and event['canonical_decision'] == sig['decision']
                and all(event[k] == sig[k] for k in ('reviewed_by', 'reviewed_at', 'p0_snapshot_sha256', 'p1_snapshot_sha256', 'p2_snapshot_sha256')), 'event_signature_binding')
        snapshots = {}
        for layer in ('p0', 'p1', 'p2'):
            p = Path(sig[layer + '_snapshot_path'])
            require(p.parent == ROOT / '15_hub_acceptance/review_snapshots', 'snapshot_scope')
            snapshots[layer] = {'path': str(p), 'sha256': sha(raw(p, sig[layer + '_snapshot_sha256']))}
        current = doc(ROOT / '14_ledgers/canonical_delivery_registry_state.json')
        rows = [r for r in current['deliveries'] if r.get('manifest_path') == str(HERE / 'review/manifest.json')]
        require(rows == [event], 'current_Registry_projection_exact')
        tail = registry_tail(HERE / 'review/manifest.json', event)
        candidates = list(signature_path.parent.glob(identity['delivery_identity'] + '.*.json'))
        require(signature_path in candidates and len(candidates) <= 64, 'signature_inventory_bound')
        for p in candidates:
            if p != signature_path:
                other = doc(p)
                require(dt.datetime.fromisoformat(other['reviewed_at']) < dt.datetime.fromisoformat(sig['reviewed_at']), 'newer_or_ambiguous_original_signature')
        state.update(event=event, signature=sig)
        return {'original_signature': actor['signature'], 'registry_event': actor['registry_readback'],
                'event_id': event['event_id'], 'decision': sig['decision'], 'reviewed_by': sig['reviewed_by'],
                'HMAC_verified_by_original_pinned_contract': True, 'signature_scope': 'source_only_not_runtime',
                'snapshots': snapshots, 'signature_candidates': len(candidates), 'bounded_tail': tail,
                'signer_process_independence_established_by_this_checker': False}

    def current_pointer():
        m = state['m']; scope = m['consumer_migration_scope']
        registry = doc(ROOT / '09_configs/research_programs_v1.json')
        pointer = registry['development_supply']
        expected = {'path': str((HERE / 'accepted/consumer_migration.json').relative_to(ROOT)), 'sha256': POINTER_SHA}
        require(pointer['consumer_migration'] == expected, 'current_R35_pointer')
        migration = json.loads(bound(expected))
        require(migration['scope'] == scope and migration['acceptance'] == m['qualification'], 'pointer_signed_scope_actor')
        require(pointer['proposal_layout_resume'] == scope['proposal_layout_resume']
                and {k: pointer[k] for k in ('path', 'sha256')} == scope['policy'], 'same_policy_layout')
        before = copy.deepcopy(doc(HERE / 'review/registry-before.json'))
        before['development_supply']['consumer_migration'] = expected
        require(before == registry, 'Registry_only_R35_pointer_change')
        pins = scope['replacement_source_pins']
        for name, digest in pins.items():
            require(Path(name).name == name and name.endswith('.py'), 'source_name')
            raw(ROOT / '10_scripts' / name, digest)
        for key, ref in scope['replacement_descriptors'].items():
            require(ref['path'] == str((HERE / 'review' / (key + '.json')).relative_to(ROOT)), 'descriptor_R35_path')
            descriptor = json.loads(bound(ref))
            for row in descriptor['sources']:
                require(row['path'] == '10_scripts/' + Path(row['path']).name
                        and row['sha256'] == pins[Path(row['path']).name], 'descriptor_current_pin')
        require(doc(HERE / 'review/consumer_migration_scope.json') == scope
                and doc(HERE / 'review/consumer_owner_scope.json') == m['consumer_owner_scope'], 'signed_scope_documents')
        state.update(pointer=expected, registry=registry)
        return {'pointer': expected, 'current24pins': pins, 'Registry_change': 'consumer_migration_only'}

    def launchers():
        plan = state['m']['launcher_plan']
        rows = plan['launchers']
        targets = {str(ROOT / '06_services/cloud-hub-api/run.sh'), str(ROOT / '06_services/cloud-hub-api/run-tls.sh'),
                   '/etc/cron.d/quant-fabric-research-observer',
                   '/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf'}
        require(len(rows) == 4 and {r['target'] for r in rows} == targets, 'exact_four_targets')
        for row in rows:
            target = Path(row['target'])
            body = raw(target, row['after_sha256'])
            staged = bound({'path': row['staged_path'], 'sha256': row['after_sha256']})
            old = raw(HERE / 'preimage/launchers' / target.name, row['before_sha256'])
            require(body == staged and old.count(plan['old_prefix'].encode()) == 1
                    and old.replace(plan['old_prefix'].encode(), plan['new_prefix'].encode(), 1) == body
                    and body.count(plan['new_prefix'].encode()) == 1
                    and plan['old_prefix'].encode() not in body, 'launcher_prefix_only_exact_bytes')
        for name, digest in plan['unchanged_production_owner_pins'].items():
            raw(Path(name), digest)
        bound(plan['receiver_config_unchanged'])
        return {'launchers': rows, 'owner_pins_checked': len(plan['unchanged_production_owner_pins']), 'receiver_unchanged': True}

    def processes():
        rows = process_rows()
        flags = {'--root': str(ROOT), '--scope': str(HERE / 'review/consumer_migration_scope.json'),
                 '--scope-sha256': sha(raw(HERE / 'review/consumer_migration_scope.json')),
                 '--owner-scope': str(HERE / 'review/consumer_owner_scope.json'),
                 '--owner-scope-sha256': sha(raw(HERE / 'review/consumer_owner_scope.json'))}
        for row in rows.values():
            argv = row['argv']
            for flag, value in flags.items():
                require(argv.count(flag) == 1 and argv[argv.index(flag) + 1] == value, 'process_scope:' + flag)
            require(argv.count('--entry') == 1, 'process_entry')
            entry = argv[argv.index('--entry') + 1]
            raw(Path(entry), state['m']['consumer_owner_scope']['entrypoints'][entry])
        state['processes'] = rows
        return {'observed_proc_cgroup_rows': rows, 'systemd_ActiveState_directly_queried': False,
                'resident_module_memory_inspected': False}

    def persisted_materializer():
        m = state['m']; wrapper = json.loads(bound(m['actual_probe']))
        typed_fields(wrapper, {'exit_code': 0, 'stderr': ''})
        require(isinstance(wrapper['stdout'], str) and len(wrapper['stdout'].encode()) <= LIMIT, 'probe_stdout_bound')
        q = json.loads(wrapper['stdout'])
        typed_fields(q, {'status': 'R29_ORIGINAL_PROPOSAL_FULL_OFFLINE_MATERIALIZATION_PASS',
                         'replay_same': True, 'dispatch': False, 'model_calls': 0, 'production_registry_write': False,
                         'independent_mechanism_increment': False, 'economic_result_upgraded': False,
                         'predecessor_custody_verified': True, 'economic_result': None,
                         'full_package_written_only_to_inert_review_directory': True,
                         'sample_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
                         'original_rejection_retained': 'PROPOSAL_REJECTED'})
        package_root = HERE / 'offline-package'
        package = doc(package_root / 'package-manifest.json', q['package_manifest_sha256'])
        refs = unique_refs(package['files'], 11)
        for row in refs.values():
            bound(row, package_root)
        for key in ('artifact_bundle', 'artifact_manifest', 'contract', 'source', 'task', 'program', 'metadata_bundle', 'metadata_registry'):
            require(refs[package[key]['path']] == package[key], 'persisted_package_ref:' + key)
        typed_fields(package, {'status': 'LOCAL_BUILDER_PACKAGE_NOT_REGISTERED', 'dispatch': False,
                               'independent_promotion': False, 'market_bytes_unchanged': True, 'metadata_bytes_unchanged': True})
        for row in package['input_references'].values():
            p = Path(row['path'])
            require(p.is_absolute() and p.is_relative_to(ROOT), 'package_input_scope')
            raw(p, row['sha256'])
        require(package['task']['sha256'] == q['task_sha256'], 'probe_persisted_task')
        task = json.loads(bound(package['task'], package_root)); params = task['params']
        require({k: params[k] for k in q['cost_inputs']} == q['cost_inputs']
                and params['parent_lineage'] == q['parent_lineage']
                and params['independent_mechanism_increment'] is False, 'actual_persisted_cost_parent')
        bound(q['request'])
        raw(Path(q['source']['path']), q['source']['sha256'])
        terminal = q['reviewed_terminal']
        typed_fields(terminal, {'status': 'BUDGET_COMPLETE', 'review_settled_trials': ['trial'],
                               'no_refund_or_automatic_budget_refill': True})
        require(terminal['review_disposition']['sha256'] == DISPOSITION_SHA, 'original_terminal_disposition')
        state['probe'] = q
        return {'actual_wrapper': m['actual_probe'], 'persisted_stdout': q,
                'package_manifest': {'path': str(package_root / 'package-manifest.json'), 'sha256': q['package_manifest_sha256']},
                'persisted_package_files_checked': 11, 'materializer_rerun': False,
                'probe_run_observed_directly_by_reviewer': False}

    def history():
        m = state['m']
        records = {}
        for name, digest in m['history_unchanged'].items():
            records[name] = {'sha256': sha(raw(ROOT / safe_relative(name), digest))}
        program = doc(PROGRAM, PROGRAM_SHA)
        require([r for r in state['registry']['programs'] if r.get('enabled') is True]
                == [{'enabled': True, 'path': str(PROGRAM.relative_to(ROOT)), 'sha256': PROGRAM_SHA}], 'same_single_enabled_program')
        trial = program['trials'][0]
        task = doc(ROOT / safe_relative(trial['task_payload_path']), trial['task_payload_sha256'])
        params = task['params']; contract = params['cashflow_evidence_contract']
        require(state['probe']['cost_inputs'] == {k: params[k] for k in state['probe']['cost_inputs']}, 'original_effective_costs')
        require(contract['max_trades'] == 1000 and params['fee'] == program['cost_model']['fee_per_side'] == 0.0005
                and params['slippage_assumption'] == program['cost_model']['slippage_per_side'] == 0.0005, 'original_cap_fees')
        disposition = json.loads(bound(state['probe']['reviewed_terminal']['review_disposition']))
        covered = disposition['covered_trials'][0]
        evidence = json.loads(bound(covered['evidence']))
        cash = evidence['structured_backtest_result']['trade_cashflow_evidence']
        require(cash['contract'] == contract and cash['status'] == 'INVALID' and cash['valid'] is False
                and cash['errors'] == [{'code': 'trade_limit_exceeded', 'field': 'trades'}]
                and cash['count']['observed'] == 4240, 'original_4240_invalid_preserved')
        typed_fields(disposition['boundaries'], {'no_refund': True, 'charges_unchanged': True,
                     'contract_cap_unchanged': True, 'economic_rerun': False, 'formal_original_conformance': False})
        require(covered['consumed'] is False and covered['raw_outcome']['formal_economic_acceptance'] is False, 'no_raw_promotion')
        policy = json.loads(bound(m['consumer_migration_scope']['policy']))
        state['policy'] = policy
        return {'original_request_decision_hashes': records, 'program_sha256': PROGRAM_SHA,
                'task_sha256': trial['task_payload_sha256'], 'original_status': 'INVALID',
                'observed_trades': 4240, 'max_trades': 1000, 'fees_per_side': 0.0005,
                'slippage_per_side': 0.0005, 'economic_result_upgraded': False,
                'policy_budget': policy['budget'], 'production_trial_rerun': False}

    def F_behavior():
        source = raw(ROOT / '10_scripts' / F_NAME, F_SHA)
        node, text = extracted_function(source, 'settled_predecessor')
        calls = [n for n in ast.walk(node) if isinstance(n, ast.Call)]
        validation = [n for n in calls if isinstance(n.func, ast.Name) and n.func.id == 'validate_request']
        require(len(validation) == 1 and {k.arg: ast.literal_eval(k.value) for k in validation[0].keywords}
                == {'for_admission': False, 'allow_resolved': True}, 'F_archival_not_admission')
        names = {n.func.id for n in calls if isinstance(n.func, ast.Name)}
        require({'verify_policy', 'canonical_request', 'received_proposal', 'model_for_round', 'visible_publication_for_recovery', 'program_runtime'} <= names, 'F_custody_calls')
        require('observed_reference.pop("abstention_proof")' in text
                and 'decision.get("source_reference") == observed_reference' in text
                and 'received = model_for_round' in text, 'F_normalize_and_correction_binding')
        live = raw(HERE / 'live_probe.py').decode()
        require(live.index('F.settled_predecessor(ROOT, scope[\'policy\'], registry)')
                < live.index('probe.main()') < live.index("value['predecessor_custody_verified'] = True"), 'persisted_probe_F_call_order')
        supply = raw(ROOT / '10_scripts/research_development_supply.py')
        _, canonical = extracted_function(supply, 'canonical_request')
        require('sqlite3.connect' in canonical and '?mode=ro' in canonical, 'original_F_DB_dependency_identified')
        return {'current_F_sha256': F_SHA, 'exact_function_sha256': sha(text.encode()),
                'persisted_actual_F_return_before_full_materialization': state['probe']['predecessor_custody_verified'],
                'full_live_F_reexecuted': False, 'basis': 'hash_bound_source_and_persisted_actual_deployment_probe',
                'DB_dependent_canonical_task_custody_not_independently_requeried': True,
                'scope': 'archival_settlement_not_new_allocation'}

    def stable():
        m = state['m']
        require(doc(ROOT / '09_configs/research_programs_v1.json', refresh=True) == state['registry'], 'Registry_changed_during_check')
        raw(HERE / 'runtime-review/manifest.json', RUNTIME_SHA, True)
        raw(HERE / 'review/deployment.json', DEPLOY_SHA, True)
        raw(HERE / 'review/manifest.json', QUAL_SHA, True)
        for name, digest in m['consumer_migration_scope']['replacement_source_pins'].items():
            raw(ROOT / '10_scripts' / name, digest, True)
        for row in m['launcher_plan']['launchers']:
            raw(Path(row['target']), row['after_sha256'], True)
        for name, digest in m['history_unchanged'].items():
            raw(ROOT / name, digest, True)
        for name in ('signature', 'registry_readback'):
            ref = json.loads(bound(m['qualification']))[name]
            raw(ROOT / ref['path'], ref['sha256'], True)
        current = doc(ROOT / '14_ledgers/canonical_delivery_registry_state.json', refresh=True)
        require([r for r in current['deliveries'] if r.get('manifest_path') == str(HERE / 'review/manifest.json')]
                == [state['event']], 'Registry_projection_changed')
        registry_tail(HERE / 'review/manifest.json', state['event'])
        after = process_rows()
        require(after == state['processes'], 'service_process_changed_during_check')
        return {'scoped_manifest_pointer_pins_launchers_history_Registry_PIDs_stable': True, 'atomic_snapshot': False}

    for name, fn in [('runtime_deployment_custody', custody), ('original_signature_and_current_Registry', authority),
                     ('current_pointer_and24pins', current_pointer), ('exact_four_launchers', launchers),
                     ('three_current_process_scopes', processes), ('persisted_full_materializer', persisted_materializer),
                     ('original_history_and_economic_boundaries', history), ('F_settled_predecessor_persisted_behavior', F_behavior),
                     ('end_readback_stability', stable)]:
        check(name, fn)
    result['limits'] = [
        'No formalAcceptance or runtime signature created; existing signature qualifies R35 source only.',
        'Original HMAC contract and current scoped Registry event verified; signer process independence not independently attested.',
        'Registry tail limited to 2MiB; no whole-ledger duplicate-event proof or wholeMission audit.',
        'Full live F custody chain needs canonical SQLite queries; not rerun. Persisted deployment probe is historical evidence.',
        'No new materialization, model call, dispatch, allocation or economic trial; no global zero-activity claim.',
        'Sequential readback only; no crash, power-loss, rollback, long-running or next-allocation completion claim.',
        'Proc argv/cgroup/start ticks and disk sources, not resident-module memory or direct systemd ActiveState.',
    ]
    result.update(status='FAIL' if any(c['status'] == 'FAIL' for c in result['checks'].values()) else 'PASS_WITH_LIMITS',
                  ended_at=utc(), elapsed_seconds=round(time.monotonic() - START, 6),
                  file_inputs=INVENTORY, maximum_file_input_bytes=LIMIT, stdout_limit_bytes=STDOUT_LIMIT,
                  distinct_recorded_input_bytes=sum(v['bytes'] for v in INVENTORY.values()),
                  input_accounting='Distinct explicit files; excludes original verifier implicit key/snapshot/root reads, proc inventory and Registry tail.')
    encoded = json.dumps(result, sort_keys=True, ensure_ascii=True)
    require(len(encoded.encode()) + 1 <= STDOUT_LIMIT, 'stdout_bound_128KiB')
    print(encoded)
    return 1 if result['status'] == 'FAIL' else 0


if __name__ == '__main__':
    source = globals().get('EVALUATOR_SOURCE_BYTES')
    if source is None:
        with open(__file__, 'rb') as stream:
            source = stream.read(STDOUT_LIMIT + 1)
    require(len(source) <= STDOUT_LIMIT, 'evaluator_source_bound')
    sys.exit(main(source))
