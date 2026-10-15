"""Stdlib-only fixed R2 -> R3 source assembly. No report/SDK imports or Hub IO."""
import argparse
import ast
import difflib
import hashlib
import json
import os
from pathlib import Path

BASE = Path(__file__).absolute().parent
SOURCE = BASE.parent / 'report-native-binding-r2-source'
FILES = ('operating_report.py', 'reporting_dimensions.py', 'reporting_evidence.py',
         'reporting_front.py', 'reporting_snapshot.py')
OLD_SPEC = 'fa09574692c404713f2b02489fa8d25f3aa9bdea10d12c8c941299dc09684bb5'
OLD_LOADER = '539fa85efdfb85273acb9aad73ab3a0df2353bcfbf49ca81a74e0c88477d45e4'
OLD_REPORT = '9a45180d7c0cb4467eaae57fd35a717167eb044f1e147802637a456d52b07ee7'
EVIDENCE_NAMES = ('REPORT_R2_PM_FIRST_DENIED_WRITE_DIAGNOSTIC.json',
                  'REPORT_R2_EXISTING_216_PM_STATE_LINK_IDENTITY.json')
EVIDENCE_SHA = ('035e8f471fb0ef1fd5aa7c8c35b5e262825acdd08973a49ce89e65e00c0a894e',
                'd19d6e3208c9eaed6d25f3923013b219b4c0f5c2eec1f3185371186b1090c4e8')


def need(ok, code):
    if not ok:raise ValueError('r3_source:' + code)


def sha(raw):return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def pairs(rows):
    result = {}
    for k, v in rows:
        need(k not in result, 'DUPLICATE_KEY')
        result[k] = v
    return result


def parsed(raw):return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: need(False, 'NONFINITE'))


def read(path):
    need(path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= 1048576, 'SOURCE_BOUND')
    return path.read_bytes()


def assignment(raw, key):
    nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.Assign) and len(n.targets) == 1
             and isinstance(n.targets[0], ast.Name) and n.targets[0].id == key]
    need(len(nodes) == 1, 'LITERAL:' + key)
    return ast.literal_eval(nodes[0].value)


def literals(raw, values):
    lines = raw.decode().splitlines(True)
    nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.Assign) and len(n.targets) == 1
             and isinstance(n.targets[0], ast.Name) and n.targets[0].id in values]
    need(len(nodes) == len(values), 'LITERAL_COUNT')
    for n in sorted(nodes, key=lambda n: n.lineno, reverse=True):
        name = n.targets[0].id
        lines[n.lineno - 1:n.end_lineno] = [name + ' = ' + repr(values[name]) + '\n']
    return ''.join(lines).encode()


def contract(receipt, binding):
    outer = parsed(receipt)
    need(outer['rc'] == 0, 'STATE_RECEIPT_FAILED')
    row = parsed(outer['stdout'].encode())
    need(row['schema'] == 'report216_existing_state_link_identity_v1', 'STATE_RECEIPT_ABI')
    key = hashlib.sha256(binding['sdk_root'].encode()).hexdigest()[:16]
    logical = Path(binding['hermes_home']) / 'installs' / key
    physical = Path(binding['sdk_root']).parent / 'installs' / key
    need(key == 'f6f3f8b09786d752' and row['logical_state'] == str(logical) and
         row['physical_state'] == str(physical), 'EXACT_ORIGINAL_STATE_PATHS')
    rows = row['identities']
    need(len(rows) == 11 and len({r['path'] for r in rows}) == 11, 'MEASURED_IDENTITIES')
    pins = {r['path']: {k: r[k] for k in ('dev', 'ino', 'mode', 'uid', 'gid', 'size', 'symlink')} for r in rows}
    need(pins[str(logical)] == {'dev': 64771, 'ino': 1063781, 'mode': 41471, 'uid': 0,
         'gid': 0, 'size': 174, 'symlink': str(physical)}, 'MEASURED_LINK_PIN')
    need(pins[str(physical)]['ino'] == 2912551 and pins[str(physical / '.install.lock')]['ino'] == 2917621,
         'MEASURED_DIRECTORY_LOCK')
    facts = next(r for r in rows if r['path'] == str(physical / 'facts.json'))
    need(facts['sha256'] == 'e8ad368c212a2a0121cba4393b40634d5a16c53c2eb962dd1c7114382d183a2b' and
         facts['ino'] == 2920048 and facts['size'] == 721, 'MEASURED_FACTS_PIN')
    need(all(r['uid'] == r['gid'] == 0 for r in rows) and
         all(r['symlink'] is None for r in rows if r['path'] != str(logical)), 'CUSTODY')
    return {'schema': 'report216_state_link_binding_v1', 'owner_uid': 0,
            'logical_state': str(logical), 'physical_state': str(physical), 'identities': pins,
            'facts_sha256': facts['sha256'], 'identity_receipt_sha256': sha(receipt),
            'generation_contract': 'fixed_facts.packages.venv.environment_under_environments_one_generation_venv'}


def assemble(old, oldloader, fragment, state_binding):
    need(set(old) == set(FILES) and sha(old['operating_report.py']) == OLD_REPORT and
         sha(oldloader) == OLD_LOADER, 'R2_OLD_BYTES')
    oldspec = assignment(oldloader, '_SPEC')
    pins = lambda bodies: {n: {'sha256': sha(bodies[n]), 'size_bytes': len(bodies[n])} for n in FILES}
    need(assignment(oldloader, '_SPEC_ID') == OLD_SPEC and oldspec['new'] == pins(old), 'R2_CLOSURE')
    inserted = literals(fragment, {'_REPORT_PM_STATE_LINK_BINDING': state_binding})
    lines = old['operating_report.py'].decode().splitlines(True)
    nodes = [n for n in ast.parse(old['operating_report.py']).body
             if isinstance(n, ast.FunctionDef) and n.name == '_report_pm_no_bootstrap']
    need(len(nodes) == 1, 'EXACT_GUARD_SLICE')
    node = nodes[0]
    start = min(n.lineno for n in [node, *node.decorator_list])
    lines[start - 1:node.end_lineno] = inserted.decode().splitlines(True)
    new = dict(old, **{'operating_report.py': ''.join(lines).encode()})
    definitions = lambda raw: {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(raw).body
                               if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    before, after = definitions(old['operating_report.py']), definitions(new['operating_report.py'])
    need({k for k in before if before[k] != after[k]} == {'_report_pm_no_bootstrap'} and
         set(after) - set(before) == {'_report_pm_state_scope'}, 'BUSINESS_AST_SCOPE')
    need(assignment(new['operating_report.py'], '_REPORT_NATIVE_BINDING') ==
         assignment(old['operating_report.py'], '_REPORT_NATIVE_BINDING'), 'SDK_PYTHON_HOME_UNCHANGED')
    spec = {'schema': 'quant-fabric/report-closure-first-migration/1',
            'scope': 'REPORT_NATIVE_STATE_LINK_REPAIR_ONLY',
            'task_id': 'report-native-binding-state-link-20261015-r3', 'old': pins(old), 'new': pins(new)}
    sid = sha(json.dumps(spec, sort_keys=True, separators=(',', ':')).encode())
    loader = literals(oldloader, {'_SPEC_ID': sid, '_SPEC': spec})
    for name, raw in new.items():compile(raw, name, 'exec', dont_inherit=True)
    compile(loader, 'operating_report.py', 'exec', dont_inherit=True)
    return sid, spec, new, loader


def load():
    old = {n: read(SOURCE / 'candidate' / n) for n in FILES}
    oldloader = read(SOURCE / 'fixed-release/operating_report_loader.py')
    fragment = read(BASE / 'state_link_guard.fragment.py')
    binding = assignment(old['operating_report.py'], '_REPORT_NATIVE_BINDING')
    evidence = {n: read(BASE.parent / n) for n in EVIDENCE_NAMES}
    need(all(sha(evidence[n]) == pin for n, pin in zip(EVIDENCE_NAMES, EVIDENCE_SHA)), 'FIXED_FULL_EVIDENCE_HASH')
    state_binding = contract(evidence[EVIDENCE_NAMES[1]], binding)
    diagnostics = [parsed(line.encode()) for line in parsed(evidence[EVIDENCE_NAMES[0]])['stdout'].splitlines()]
    need(diagnostics[0]['first_failure']['predicate'] == 'PM_WRITE_OUTSIDE_LEASE_SCOPE' and
         diagnostics[0]['native_send_attempted'] is False and
         diagnostics[1]['mutating_events_observed_not_authorized_or_replayed'][0]['event'] == 'os.mkdir' and
         diagnostics[1]['mutating_events_observed_not_authorized_or_replayed'][0]['path'] == state_binding['logical_state'],
         'FIRST_DENIED_EVENT')
    sid, spec, new, loader = assemble(old, oldloader, fragment, state_binding)
    return old, oldloader, binding, evidence, state_binding, sid, spec, new, loader


def outputs():
    old, oldloader, binding, evidence, state_binding, sid, spec, new, loader = load()
    release = {'SPEC.json': encoded(spec), 'loader/operating_report.py': loader,
               'STATE_LINK_BINDING.json': encoded(state_binding), 'SDK_BINDING_UNCHANGED.json': encoded(binding)}
    release.update({'generations/old/' + n: raw for n, raw in old.items()})
    release.update({'generations/new/' + n: raw for n, raw in new.items()})
    release['RELEASE.json'] = encoded({'schema': 'report_state_link_source_release_v3',
        'status': 'SOURCE_MATERIALIZED_NOT_INSTALLED_NOT_PREFLIGHTED_NOT_SENT', 'old_spec_id': OLD_SPEC,
        'spec_id': sid, 'old_loader_sha256': sha(oldloader), 'new_loader_sha256': sha(loader),
        'new_report_sha256': sha(new['operating_report.py']), 'state_link_binding_sha256': sha(encoded(state_binding)),
        'sdk_binding_unchanged_sha256': sha(encoded(binding)), 'SDK_imported': False,
        'production_changed': False, 'native_send_attempted': False, 'Gauss_review': 'PENDING_NOT_SELF_SIGNED'})
    out = {'release/' + rel: raw for rel, raw in release.items()}
    out.update({'versions/' + sid + '/' + rel: raw for rel, raw in release.items()})
    out.update({'originals/' + n: raw for n, raw in old.items()})
    out['originals/operating_report_loader.py'] = oldloader
    out.update({'candidate/' + n: raw for n, raw in new.items()})
    out.update({'evidence/' + n: raw for n, raw in evidence.items()})
    # AST-only fixtures may select functions from these pinned sources; no SDK initializer runs.
    for rel, pin in binding['sdk_sources'].items():
        raw = read(SOURCE / 'sdk-originals' / rel)
        need(sha(raw) == pin['sha256'] and len(raw) == pin['bytes'], 'SDK_SOURCE_COPY_PIN')
        out['sdk-originals/' + rel] = raw
    text = read(SOURCE / 'preflight_report_sender.py')
    out['preflight_report_sender_r3.py'] = literals(text, {'SPEC_ID': sid, 'REPORT_SHA': sha(new['operating_report.py'])})
    delta = ''.join(difflib.unified_diff(old['operating_report.py'].decode().splitlines(True),
        new['operating_report.py'].decode().splitlines(True), fromfile='R2/operating_report.py', tofile='R3/operating_report.py'))
    out['R3_REPORT_DELTA.patch'] = delta.encode()
    out['SOURCE_MANIFEST.json'] = encoded({'schema': 'report_state_link_source_manifest_v3', 'spec_id': sid,
        'status': 'SOURCE_ONLY_PENDING_GAUSS_NOT_PRODUCTION_ACCEPTANCE', 'old_spec_id': OLD_SPEC,
        'files': {n: {'sha256': sha(raw), 'bytes': len(raw)} for n, raw in sorted(out.items())},
        'inputs': {n: sha(raw) for n, raw in evidence.items()}, 'signature': None})
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--materialize', action='store_true', help='Create missing fixed local source artifacts only')
    args = parser.parse_args()
    # No Hub-side source generation, targets, SDK activation or environment selection.
    need(BASE.name == 'report-native-binding-state-link-r3' and
         not BASE.is_relative_to('/opt/quant-fabric'), 'OFFLINE_FIXED_PACKAGE_ONLY')
    out = outputs()
    for rel, raw in sorted(out.items()):
        path = BASE / rel
        need(path.is_relative_to(BASE) and not path.is_symlink(), 'OUTPUT_CUSTODY')
        if path.exists():need(read(path) == raw, 'EXISTING_OUTPUT_DRIFT:' + rel)
        elif args.materialize:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            need(path.parent.resolve(strict=True) == path.parent, 'OUTPUT_PARENT_ALIAS')
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        else:need(False, 'MISSING_OUTPUT:' + rel)
    print(json.dumps({'status': 'SOURCE_ARTIFACTS_EXACT_NOT_DEPLOYED', 'artifacts': len(out),
                      'spec_id': parsed(out['release/RELEASE.json'])['spec_id'], 'SDK_imported': False,
                      'network_or_send_calls': 0}));return 0


if __name__ == '__main__':
    try:raise SystemExit(main())
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'SOURCE_REFUSED_NOT_DEPLOYED',
                          'predicate': str(exc) if type(exc) is ValueError else type(exc).__name__}));raise SystemExit(2)
