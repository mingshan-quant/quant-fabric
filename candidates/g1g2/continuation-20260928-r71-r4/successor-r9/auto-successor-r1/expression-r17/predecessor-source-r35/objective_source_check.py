"""Carver's independent predeployment checks; stdout only, never qualification."""
import argparse
import ast
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import sys

ROOT = Path('/opt/quant-fabric')
EXPR = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
               'r71-integration/auto-successor-r1/expression-r17')
OLD = EXPR / 'reviewed-terminal-r31'
HERE = EXPR / 'predecessor-source-r35'
F = 'research_development_finite_allocation.py'
OLD_F = '45a32f83b75a0c3ab49d5ab0a5c53184a58fba652f1b2fde88600e5867c873dc'
NEW_F = 'faea522e5393ae78e0b8eb7d8b0fd577bce411063dcef6cd588c48259a78238c'
PRIOR = '7c6c178fd62d0c89bad3e98670bc4d3eea0f9e8c6cc80253e18afdb7ae0d415f'
OLD_POINTER = '69178fd6ab85edb55c9e2e8c3e711c9a5ab003f05b526936d36e70d0e3b8ec40'
ROOT_SHA = '30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619'
M_SHA = '7e62b0e5f6e72a67eb4795231425698741075993aded729dfc15bf2c7c7dc667'
LAUNCHERS = (ROOT / '06_services/cloud-hub-api/run.sh', ROOT / '06_services/cloud-hub-api/run-tls.sh',
             Path('/etc/cron.d/quant-fabric-research-observer'),
             Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf'))
SEEN = {}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, pin=None):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path, 'physical_path:' + str(path))
    require(path.is_relative_to(ROOT) or path in LAUNCHERS, 'read_scope')
    require('14_ledgers' not in path.parts and path.suffix.lower() not in
            {'.key', '.pem', '.sqlite', '.sqlite3', '.db'} and
            not any(x.startswith('.') or x.lower() in {'secrets', 'credentials'} for x in path.parts), 'forbidden_input')
    if not path.exists():
        raise FileNotFoundError(str(path))
    require(path.is_file() and path.stat().st_size <= 2097152, 'bounded_file:' + str(path))
    with path.open('rb') as handle:
        raw = handle.read(2097153)
    require(len(raw) <= 2097152 and (pin is None or sha(raw) == pin), 'hash:' + str(path))
    item = {'sha256': sha(raw), 'bytes': len(raw)}
    require(str(path) not in SEEN or SEEN[str(path)] == item, 'input_changed:' + str(path))
    SEEN[str(path)] = item
    return raw


def decode(raw):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, 'duplicate_json_key')
            out[key] = value
        return out
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))


def reference(ref):
    require(type(ref) is dict and set(ref) == {'path', 'sha256'}, 'reference_shape')
    p = Path(ref['path'])
    require(not p.is_absolute() and '..' not in p.parts, 'reference_scope')
    return read(ROOT / p, ref['sha256'])


def ast_delta(before, after):
    require(sha(before) == OLD_F and sha(after) == NEW_F, 'exact_F_bytes')
    a, b = ast.parse(before), ast.parse(after)
    def retained(tree):
        nodes = [n for n in tree.body if not (isinstance(n, ast.FunctionDef) and n.name == 'settled_predecessor')]
        return ast.dump(ast.Module(body=nodes, type_ignores=[]), include_attributes=False)
    require(retained(a) == retained(b), 'non_predecessor_AST_delta')
    require(sum(isinstance(n, ast.FunctionDef) and n.name == 'settled_predecessor' for n in b.body) == 1,
            'one_predecessor_function')


def fence(event, args):
    if event == 'open':
        mode, flags = args[1:3]
        require(not (isinstance(mode, str) and any(c in mode for c in 'wax+')) and
                not (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)),
                'write_open_denied')
    require(event not in {'sqlite3.connect', 'socket.connect', 'socket.bind', 'subprocess.Popen',
                         'os.system', 'os.fork', 'os.posix_spawn', 'os.mkdir', 'os.remove', 'os.rename',
                         'os.rmdir', 'os.link', 'os.symlink', 'os.chmod', 'os.chown', 'os.truncate', 'os.utime'},
            'external_or_mutation_denied:' + event)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest-sha256', help='Required for candidate-ready result; use independently frozen SHA')
    args = parser.parse_args()
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError('wall_60s')))
    signal.alarm(60)
    resource.setrlimit(resource.RLIMIT_AS, (536870912, 536870912))
    sys.addaudithook(fence)
    started = datetime.now(timezone.utc).isoformat()
    checks = []
    state = {}
    def check(name, fn):
        try:
            details = fn()
            checks.append({'name': name, 'status': 'PASS', 'details': details})
        except FileNotFoundError as exc:
            checks.append({'name': name, 'status': 'NOT_READY', 'details': str(exc)})
        except Exception as exc:
            checks.append({'name': name, 'status': 'FAIL', 'details': type(exc).__name__ + ':' + str(exc)})

    def current():
        require(sys.platform == 'linux' and ROOT.resolve() == ROOT, 'actual_root_only')
        pointer = decode(read(ROOT / '00_root_seed/current_root_package.json'))
        active = Path(pointer['path'])
        require(active.parent == ROOT / '00_root_seed' and pointer['sha256'] == ROOT_SHA, 'current_Root_identity')
        read(active, ROOT_SHA)
        prior = decode(read(OLD / 'review/manifest.json', PRIOR))
        before = read(ROOT / '09_configs/research_programs_v1.json')
        p = decode(before)['development_supply']
        accepted_ref = {'path': str((OLD / 'accepted/consumer_migration.json').relative_to(ROOT)), 'sha256': OLD_POINTER}
        require(p['enabled'] is True and p['consumer_migration'] == accepted_ref, 'current_R31_pointer')
        accepted = decode(reference(accepted_ref))
        require(accepted['scope'] == prior['consumer_migration_scope'], 'R31_scope_bytes')
        pins = prior['consumer_migration_scope']['replacement_source_pins']
        require(type(pins) is dict and len(pins) == 24 and pins[F] == OLD_F and
                pins['research_supply_migration.py'] == M_SHA, 'fixed_current24')
        for name, pin in pins.items():
            require(Path(name).name == name and name.endswith('.py'), 'source_name')
            read(ROOT / '10_scripts' / name, pin)
        state.update(prior=prior, registry=before, accepted=accepted, pins=pins)
        return {'live_source_count': 24, 'Root_sha256': ROOT_SHA, 'authentication_executed': False}
    check('current_Root_R31_pointer_24_preimages', current)

    if 'prior' in state:
        check('candidate_F_AST', lambda: ast_delta(read(ROOT / '10_scripts' / F, OLD_F), read(HERE / F, NEW_F)))
        def prospective():
            path = HERE / 'review/manifest.json'
            if not path.exists():
                raise FileNotFoundError(str(path))
            require(args.manifest_sha256 is not None, 'independently_frozen_candidate_SHA_required')
            m = decode(read(path, args.manifest_sha256))
            old = state['prior']; a, b = old['consumer_migration_scope'], m['consumer_migration_scope']
            expected = dict(state['pins']); expected[F] = NEW_F
            require(m['registry_role'] == 'CURRENT_FROZEN_DELIVERY' and type(m['changed_source_count']) is int
                    and m['changed_source_count'] == 1 and m['original_source_pins'] == state['pins'], 'one_F_manifest')
            require(m['prior_manifest'] == {'path': str((OLD / 'review/manifest.json').relative_to(ROOT)), 'sha256': PRIOR}
                    and m['prior_acceptance'] == state['accepted']['acceptance'], 'old_custody_refs')
            require(m['prior_migration'] == decode(state['registry'])['development_supply']['consumer_migration'], 'prior_pointer')
            require(b['replacement_source_pins'] == expected and set(a) == set(b), 'only_F_closure_delta')
            require(all(a[k] == b[k] for k in a if k not in {'replacement_source_pins', 'replacement_descriptors'}),
                    'unchanged_policy_effects_expression_layout_reviewed_terminal')
            require(m['history_unchanged'] == old['history_unchanged'], 'same_history')
            require(read(HERE / 'review/registry-before.json') == state['registry'], 'registry_preimage')
            require(decode(read(HERE / 'review/consumer_migration_scope.json')) == b, 'scope_file')
            read(HERE / 'preimage' / F, OLD_F)
            require(m['candidate_source'] == {'path': str((HERE / F).relative_to(ROOT)), 'sha256': NEW_F}, 'candidate_ref')
            for k in ('candidate_deployed', 'new_allocation', 'economic_promotion'):
                require(m[k] is False, 'source_only:' + k)
            require(type(m['new_model_proposals']) is int and m['new_model_proposals'] == 0
                    and m['economic_result'] is None, 'no_model_or_economic_grant')
            require(set(a['replacement_descriptors']) == set(b['replacement_descriptors']), 'descriptor_set')
            for key, ref in b['replacement_descriptors'].items():
                require(ROOT / ref['path'] == HERE / 'review' / (key + '.json'), 'descriptor_path')
                expected_desc = decode(reference(a['replacement_descriptors'][key]))
                for row in expected_desc['sources']:
                    name = Path(row['path']).name
                    require(row['path'] == '10_scripts/' + name and row['sha256'] == state['pins'][name], 'old_descriptor_pin')
                    if name == F:
                        row['sha256'] = NEW_F
                require(decode(reference(ref)) == expected_desc, 'descriptor_only_F:' + key)
            rows = m['files']
            require(type(rows) is list and 0 < len(rows) <= 64 and len({r['path'] for r in rows}) == len(rows), 'unique_refs_le64')
            for row in rows:
                raw = reference({k: row[k] for k in ('path', 'sha256')})
                require(type(row['bytes']) is int and row['bytes'] == len(raw), 'exact_ref_bytes')
            state['candidate'] = m
            return {'candidate_manifest_sha256': args.manifest_sha256, 'refs': len(rows), 'qualification_implied': False}
        check('prospective_scope_descriptors_manifest', prospective)
        if 'candidate' in state:
            def launchers():
                old, m = state['prior'], state['candidate']
                owners = copy.deepcopy(old['consumer_owner_scope'])
                del owners['entrypoints'][str(OLD / 'live_probe.py')]
                owners['entrypoints'][str(HERE / 'live_probe.py')] = sha(read(HERE / 'live_probe.py'))
                require(m['consumer_owner_scope'] == owners and
                        decode(read(HERE / 'review/consumer_owner_scope.json')) == owners, 'owner_probe_only')
                a, b = old['launcher_plan'], m['launcher_plan']
                require(set(a) == set(b) and all(a[k] == b[k] for k in a if k not in {'old_prefix', 'new_prefix', 'launchers'}), 'launcher_other_fields')
                prefix = a['new_prefix']
                for name in ('consumer_migration_scope.json', 'consumer_owner_scope.json'):
                    p, q = OLD / 'review' / name, HERE / 'review' / name
                    prefix = prefix.replace(str(p), str(q)).replace(sha(read(p)), sha(read(q)))
                require(b['old_prefix'] == a['new_prefix'] and b['new_prefix'] == prefix, 'prefix_scope_refs_only')
                require(len(b['launchers']) == 4 and tuple(Path(r['target']) for r in b['launchers']) == LAUNCHERS, 'exact_four_targets')
                for row, prior_row in zip(b['launchers'], a['launchers']):
                    target = Path(row['target']); raw = read(target, prior_row['after_sha256'])
                    require(row['before_sha256'] == prior_row['after_sha256'] and raw.count(b['old_prefix'].encode()) == 1, 'launcher_CAS')
                    require(ROOT / row['staged_path'] == HERE / 'launchers' / target.name, 'launcher_staged_path')
                    require(reference({'path': row['staged_path'], 'sha256': row['after_sha256']}) ==
                            raw.replace(b['old_prefix'].encode(), b['new_prefix'].encode(), 1), 'launcher_prefix_only')
                    require(read(HERE / 'preimage/launchers' / target.name) == raw, 'launcher_retained_preimage')
                reference(b['receiver_config_unchanged'])
                for path, pin in b['unchanged_production_owner_pins'].items():
                    read(Path(path), pin)
                return {'launchers': 4, 'owner_change': 'probe_entry_only'}
            check('owner_scope_exact_launcher_CAS', launchers)
        def history():
            for path, pin in state['prior']['history_unchanged'].items():
                reference({'path': path, 'sha256': pin})
            return {'history_files': len(state['prior']['history_unchanged'])}
        check('immutable_original_history', history)
        def stability():
            for path, item in list(SEEN.items()):
                read(Path(path), item['sha256'])
            return {'rechecked_inputs': len(SEEN)}
        check('end_readback_stability', stability)
    status = ('FAIL' if any(c['status'] == 'FAIL' for c in checks) else
              'NOT_READY' if any(c['status'] == 'NOT_READY' for c in checks) else
              'PASS_PREDEPLOYMENT_BYTES_ONLY')
    print(json.dumps({'author': 'Carver independent review', 'status': status, 'started_at_utc': started,
                      'ended_at_utc': datetime.now(timezone.utc).isoformat(), 'checks': checks, 'inputs': SEEN,
                      'source_qualification_implied': False, 'signature_authority': False,
                      'production_writes': 0, 'DB_or_ledger_reads': 0,
                      'limits': ['no HMAC/Registry acceptance executed', 'no deploy/probe/import of candidate code',
                                 'no atomic snapshot, crash recovery or resident-memory proof']}, sort_keys=True))
    return 1 if status == 'FAIL' else 2 if status == 'NOT_READY' else 0


if __name__ == '__main__':
    raise SystemExit(main())
