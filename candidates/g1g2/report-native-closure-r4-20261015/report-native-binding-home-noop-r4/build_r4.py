"""Offline fixed R3 -> R4 source closure and mechanical R3 publisher rebase."""
import ast
import difflib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

BASE = Path(__file__).absolute().parent
PARENT = BASE.parent
OLD = PARENT / 'report-native-binding-state-link-r3'
PUB = PARENT / 'report-closure-publication-r4'
ORIGINALS = PARENT / 'report216-home-initialization-originals'
FILES = ('operating_report.py', 'reporting_dimensions.py', 'reporting_evidence.py', 'reporting_front.py', 'reporting_snapshot.py')
OLD_ID = 'a4b3267987bb5653a4e72ec3264a8985706673d3156fa7df57997ee58f809223'
OLD_ENTRY = '314294ca2cd682e51308834fcc80ee9e929796df703e23e274f30fc496a3707f'
OLD_REPORT = '735f1f1b365d33374b8eb8e919a5dc400a9d8e37d9e78a44f2c8d641b1cc46fc'
INPUT = 'REPORT_R4_CURRENT_A4B326_PRODUCTION_PREFLIGHT.json'
INPUT_SHA = '4dd731ae2ce90591a3d5b25f25735d56864afaa0a842ab0bd65374ca50382b42'
EVIDENCE = {
    'REPORT216_CONFIG_HOME_MANDATORY_SOURCE_CALL_MAP.json': '024ec9fbf09ce69f8d64d22d1bab4eed550952f5ea7a9a3668117b1a81fbec16',
    'REPORT216_HOME_INITIALIZATION_EXACT_EXISTING_METADATA.json': '6e04fc77d6040b23f120e9f5fb18fede69ac928c34351884f773a3cfa24bfdea',
    'REPORT_R3_PM_FIRST_DENIED_WRITE_DIAGNOSTIC.json': '0386a67a0163e85dcf59dc90770661202baf052f999db188fb91fc275d53d911'}


def need(ok, code):
    if not ok:raise ValueError('r4:' + code)


def sha(raw):return hashlib.sha256(raw).hexdigest()
def enc(value):return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()
def read(path, pin=None):
    need(path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= 1048576, 'SOURCE_CUSTODY')
    raw = path.read_bytes(); need(pin is None or sha(raw) == pin, 'SOURCE_PIN:' + path.name); return raw


def literal(raw, name):
    n = next(n for n in ast.parse(raw).body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name)
    return ast.literal_eval(n.value)


def literals(raw, values):
    lines = raw.decode().splitlines(True)
    nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in values]
    need(len(nodes) == len(values), 'LITERAL_COUNT')
    for n in sorted(nodes, key=lambda n: n.lineno, reverse=True):
        key = n.targets[0].id; lines[n.lineno-1:n.end_lineno] = [key + ' = ' + repr(values[key]) + '\n']
    return ''.join(lines).encode()


def replace(raw, pairs):
    text = raw.decode()
    for old, new in pairs:
        need(text.count(old) == 1, 'EXACT_RULE:' + old[:80]); text = text.replace(old, new, 1)
    return text.encode()


def function(raw, name):
    n = next(n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name == name)
    start = min(x.lineno for x in (n, *n.decorator_list))
    return ''.join(raw.decode().splitlines(True)[start-1:n.end_lineno]).encode()


def inputs():
    evidence = {n: read(PARENT / n, h) for n, h in EVIDENCE.items()}
    index = json.loads(read(ORIGINALS / 'INDEX.json', 'e4c5a4fb5874ea8beba54af9ed52157da94c45a4770713d545ada716eab58f0b'))
    bodies = {r['rel']: read(ORIGINALS / r['rel'], r['body_sha256']) for r in index['members']}
    for r in json.loads(read(ORIGINALS / 'INDEX_ADDITIONAL_MANDATORY.json', '3962d29579d778ef20ca1bf5c3fe78a38aaca1e755505a2836840e18fb87c6d4')):
        bodies[r['path']] = read(ORIGINALS / r['path'], r['body_sha256'])
    bodies['INDEX.json'] = read(ORIGINALS / 'INDEX.json')
    bodies['INDEX_ADDITIONAL_MANDATORY.json'] = read(ORIGINALS / 'INDEX_ADDITIONAL_MANDATORY.json')
    pins = {r['rel']: {'sha256': r['whole_source_sha256'], 'bytes': r['whole_source_bytes']} for r in index['members']}
    pins['hermes_cli/config_backups.py'] = {'sha256': 'a923aeb156eac44b055ebc2cea458dfd4ee1dbfe7cf0694fd7a55da751b3f1aa', 'bytes': 4395}
    pins['hermes_constants.py'] = {'sha256': '5d43e6102c69748a2e64fc91623a49e1b0d76623416ce4ec37f23f216c3ce91f', 'bytes': 63744}
    calls = json.loads(json.loads(evidence['REPORT216_CONFIG_HOME_MANDATORY_SOURCE_CALL_MAP.json'])['stdout'])
    constants = ast.parse(calls['constants'][0]); subdirs = ast.literal_eval(constants.body[0].value)
    need(len(subdirs) == 10, 'ORIGINAL_SUBDIRECTORIES')
    binding = {'schema': 'report216_current_protected_home_noop_v1', 'home': '/opt/quant-fabric/09_configs/hermes',
        'owner_uid': 0, 'subdirectories': subdirs,
        'unset_environment': ['HERMES_MANAGED', 'HERMES_HOME_MODE', 'HERMES_UID', 'HERMES_GID'],
        'init_sources': pins, 'loaded_abi': {
            'hermes_cli/config.py': ['is_managed', '_secure_dir', '_ensure_default_soul_md', 'ensure_hermes_home', '_load_config_impl'],
            'hermes_cli/config_home.py': ['_ensure_directory', 'initialize_home'],
            'hermes_cli/config_backups.py': ['backup_config', 'list_config_backups', '_sweep_legacy_siblings'],
            'hermes_constants.py': ['get_managed_system', 'apply_secure_dir_policy'],
            'hermes_cli/plugins_discovery.py': ['_get_enabled_plugins', '_get_disabled_plugins'],
            'providers/__init__.py': ['_discover_entry_point_providers']},
        'runtime_capture': 'current_protected_directories_config_SOUL_latest_good_no_legacy_sweep',
        'historical_home_hashes_inodes_and_backup_names': 'EVIDENCE_ONLY_NOT_RUNTIME_PINS',
        'native_soul_predicate': 'original_config_import_binding_and_loaded_source_ABI_no_heuristic_or_monkeypatch'}
    return evidence, bodies, binding


def assemble():
    evidence, bodies, binding = inputs()
    old = {n: read(OLD / 'candidate' / n) for n in FILES}
    need(sha(old['operating_report.py']) == OLD_REPORT, 'FROZEN_R3_REPORT')
    oldloader = read(OLD / 'release/loader/operating_report.py', OLD_ENTRY)
    need(literal(oldloader, '_SPEC_ID') == OLD_ID, 'OLD_SPEC')
    guard = function(old['operating_report.py'], '_report_pm_no_bootstrap')
    rules = [
        ("    scope = None\n", "    scope = None\n    home_scope = None\n"),
        ("            if scope is not None:scope['recheck']()", "            if scope is not None:scope['recheck']()\n            if home_scope is not None:home_scope['recheck']()"),
        ("        operation = None\n", "        if event in {'os.putenv', 'os.unsetenv'} and args and os.fsdecode(args[0]) in {'HERMES_HOME', 'HERMES_MANAGED', 'HERMES_HOME_MODE', 'HERMES_UID', 'HERMES_GID'}:\n            deny('DEPENDENCY_ENVIRONMENT', 'HOME_NOOP_REPAIR_REQUIRED')\n        operation = None\n"),
        ("        elif event in {'os.mkdir', 'os.remove'}:operation = event.split('.')[1]", "        elif event == 'os.chmod':operation = 'home-chmod'\n        elif event in {'os.mkdir', 'os.remove'}:operation = event.split('.')[1]"),
        ("            try:permitted = scope is not None and args and scope['allowed'](args[0], operation, args)",
         "            try:permitted = bool(args) and ((home_scope is not None and home_scope['allowed'](args[0], operation, args)) or (scope is not None and scope['allowed'](args[0], operation, args)))"),
        ("    sys.addaudithook(audit)", "    home_scope = _report_home_noop_scope()\n    state['home_noop'] = home_scope['observation']\n    sys.addaudithook(audit)"),
        ("        recheck()\n        if state['denied']", "        recheck()\n        home_scope['finish']()\n        if state['denied']")]
    newguard = replace(guard, rules)
    fragment = literals(read(BASE / 'home_noop.fragment.py'), {'_REPORT_HOME_NOOP_BINDING': binding})
    report = replace(old['operating_report.py'], [(guard.decode(), (fragment + b'\n\n' + newguard).decode()),
        ("'ORIGINAL_PM_STATE_SCOPE','PM_PUBLICATION_PENDING'", "'ORIGINAL_PM_STATE_SCOPE','PM_PUBLICATION_PENDING','HOME_NOOP_IDENTITY_DRIFT','HOME_NOOP_SOURCE_DRIFT','HOME_NOOP_REPAIR_REQUIRED'")])
    new = dict(old, **{'operating_report.py': report})
    need(function(report, '_report_pm_state_scope') == function(old['operating_report.py'], '_report_pm_state_scope'), 'PM_HELPER_EXACT')
    need(literal(report, '_REPORT_PM_STATE_LINK_BINDING') == literal(old['operating_report.py'], '_REPORT_PM_STATE_LINK_BINDING'), 'PM_BINDING_EXACT')
    need(literal(report, '_REPORT_NATIVE_BINDING') == literal(old['operating_report.py'], '_REPORT_NATIVE_BINDING'), 'ORIGINAL_8_BINDING_EXACT')
    defs = lambda raw: {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(raw).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    a, b = defs(old['operating_report.py']), defs(report)
    need({k for k in a if a[k] != b[k]} == {'_report_pm_no_bootstrap'} and set(b)-set(a) == {'_report_home_noop_scope'}, 'AFFECTED_AST_SCOPE')
    pins = lambda group: {n: {'sha256': sha(raw), 'size_bytes': len(raw)} for n, raw in group.items()}
    spec = {'schema': 'quant-fabric/report-closure-first-migration/1', 'scope': 'REPORT_NATIVE_HOME_NOOP_ONLY',
            'task_id': 'report-native-binding-home-noop-20261015-r4', 'old': pins(old), 'new': pins(new)}
    sid = sha(json.dumps(spec, sort_keys=True, separators=(',', ':')).encode())
    loader = literals(oldloader, {'_SPEC_ID': sid, '_SPEC': spec})
    for n, raw in new.items():compile(raw, n, 'exec', dont_inherit=True)
    compile(loader, 'loader', 'exec', dont_inherit=True)
    return old, oldloader, new, loader, spec, sid, binding, evidence, bodies, rules


def source_outputs():
    old, oldloader, new, loader, spec, sid, binding, evidence, bodies, rules = assemble()
    sdk = literal(old['operating_report.py'], '_REPORT_NATIVE_BINDING')
    rel = {'SPEC.json': enc(spec), 'loader/operating_report.py': loader, 'HOME_NOOP_BINDING.json': enc(binding),
           'SDK_BINDING_UNCHANGED.json': enc(sdk)}
    rel.update({'generations/old/' + n: raw for n, raw in old.items()})
    rel.update({'generations/new/' + n: raw for n, raw in new.items()})
    rel['RELEASE.json'] = enc({'schema': 'report_home_noop_source_release_v4', 'status': 'SOURCE_ONLY_NOT_INSTALLED_NOT_SENT',
        'old_spec_id': OLD_ID, 'spec_id': sid, 'old_loader_sha256': OLD_ENTRY, 'new_loader_sha256': sha(loader),
        'new_report_sha256': sha(new['operating_report.py']), 'home_binding_sha256': sha(enc(binding)),
        'original_8_SDK_binding_unchanged_sha256': sha(enc(sdk)), 'Gauss_review': 'PENDING_NOT_SELF_SIGNED'})
    out = {'release/' + n: raw for n, raw in rel.items()}
    out.update({'versions/' + sid + '/' + n: raw for n, raw in rel.items()})
    out.update({'candidate/' + n: raw for n, raw in new.items()})
    out.update({'originals/' + n: raw for n, raw in old.items()})
    out['originals/operating_report_loader.py'] = oldloader
    out.update({'initialization-originals/' + n: raw for n, raw in bodies.items()})
    out.update({'evidence/' + n: raw for n, raw in evidence.items()})
    out['PM_STATE_LINK_BINDING_UNCHANGED.json'] = enc(literal(new['operating_report.py'], '_REPORT_PM_STATE_LINK_BINDING'))
    out['GUARD_RULES.json'] = enc(rules)
    out['R4_REPORT_DELTA.patch'] = ''.join(difflib.unified_diff(old['operating_report.py'].decode().splitlines(True),
        new['operating_report.py'].decode().splitlines(True), fromfile='R3/operating_report.py', tofile='R4/operating_report.py')).encode()
    preflight = literals(read(OLD / 'preflight_report_sender_r3.py'), {'SPEC_ID': sid, 'REPORT_SHA': sha(new['operating_report.py'])})
    out['preflight_report_sender_r4.py'] = replace(preflight, [
        ("'native_send_attempted':False,'QQ_Email_Model_Provider_calls':0,", "'native_send_attempted':False,'QQ_Email_Model_Provider_calls':0,\n            'home_noop_observations':getattr(report,'_REPORT_HOME_NOOP_OBSERVATIONS',[]),"),
        ("'first_failure':failure,'native_send_attempted':False,'QQ_Email_Model_Provider_calls':0}", "'first_failure':failure,'native_send_attempted':False,'QQ_Email_Model_Provider_calls':0,\n            'home_noop_observations':getattr(report,'_REPORT_HOME_NOOP_OBSERVATIONS',[]) if report is not None else []}")])
    out['SOURCE_MANIFEST.json'] = enc({'schema': 'report_home_noop_fixed_source_v4', 'spec_id': sid,
        'historical_HOME_metadata': 'EVIDENCE_ONLY_NOT_RUNTIME_GATE', 'signature': None,
        'files': {n: {'sha256': sha(raw), 'bytes': len(raw)} for n, raw in sorted(out.items())}})
    return out


def publisher_outputs():
    _, _, _, loader, _, sid, _, _, _, _ = assemble()
    raw = read(PARENT / 'report-closure-publication-r3/publish_closure.py', 'bdd1380808c78a190ed99ea5cf73d6218950e3a807f8dcbd3869de3de29a3f3a')
    read(PARENT / INPUT, INPUT_SHA)
    rules = [("OLD_ID = 'fa09574692c404713f2b02489fa8d25f3aa9bdea10d12c8c941299dc09684bb5'", "OLD_ID = '" + OLD_ID + "'"),
        ("NEW_ID = '" + OLD_ID + "'", "NEW_ID = '" + sid + "'"),
        ("OLD_ENTRY = '539fa85efdfb85273acb9aad73ab3a0df2353bcfbf49ca81a74e0c88477d45e4'", "OLD_ENTRY = '" + OLD_ENTRY + "'"),
        ("NEW_ENTRY = '" + OLD_ENTRY + "'", "NEW_ENTRY = '" + sha(loader) + "'"),
        ("INPUT_SHA = '54bad0b4ac7f6ad57b04c8ba9385f85b78cf4cbd05b73cbe0b085694bd9d5e18'", "INPUT_SHA = '" + INPUT_SHA + "'"),
        ("PREFLIGHT_NAME = 'REPORT_R3_CURRENT_FA095_PRODUCTION_PREFLIGHT.json'", "PREFLIGHT_NAME = '" + INPUT + "'"),
        ("report-native-binding-state-link-r3/release", "report-native-binding-home-noop-r4/release"),
        ("BASE == HUB_SCOPE / 'report-closure-publication-r3'", "BASE == HUB_SCOPE / 'report-closure-publication-r4'"),
        ("report-native-binding-state-link-r3/originals/operating_report_loader.py", "report-native-binding-home-noop-r4/originals/operating_report_loader.py"),
        ("release.parent == HUB_SCOPE / 'report-native-binding-state-link-r3'", "release.parent == HUB_SCOPE / 'report-native-binding-home-noop-r4'")]
    new = replace(raw, rules)
    defs = lambda code: {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(code).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    a, b = defs(raw), defs(new)
    need(set(a) == set(b) and {k for k in a if a[k] != b[k]} == {'normalize_preflight', 'main'}, 'PUBLISHER_TRANSACTIONS_EXACT')
    out = {'publish_closure.py': new, 'baseline/R3_publish_closure.py': raw, 'INPUT_PREFLIGHT.json': read(PARENT / INPUT, INPUT_SHA),
           'REBASE_RULES.json': enc(rules), 'PUBLISHER_R4_DELTA.patch': ''.join(difflib.unified_diff(raw.decode().splitlines(True),
                new.decode().splitlines(True), fromfile='R3/publish_closure.py', tofile='R4/publish_closure.py')).encode()}
    out['REBASE_MANIFEST.json'] = enc({'schema': 'publisher_r4_data_only_rebase_v1', 'status': 'LOCAL_SOURCE_ONLY_GAUSS_PENDING',
        'old_spec': OLD_ID, 'new_spec': sid, 'input_sha256': INPUT_SHA, 'signature': None,
        'transaction_AST': 'EXACT_R3', 'files': {n: {'sha256': sha(v), 'bytes': len(v)} for n, v in out.items()}})
    return out


def materialize(root, out):
    need(root in (BASE, PUB) and not root.is_relative_to('/opt/quant-fabric'), 'LOCAL_ONLY_FIXED_OUTPUT')
    for rel, raw in out.items():
        path = root / rel
        if os.path.lexists(path):need(read(path) == raw, 'OUTPUT_DRIFT:' + rel)
        elif '--materialize' in sys.argv:
            path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            need(path.parent.resolve(strict=True) == path.parent, 'OUTPUT_ALIAS')
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, 'wb') as f:f.write(raw); f.flush(); os.fsync(f.fileno())
        else:need(False, 'MISSING_OUTPUT:' + rel)


if __name__ == '__main__':
    source, publisher = source_outputs(), publisher_outputs()
    materialize(BASE, source); materialize(PUB, publisher)
    print(json.dumps({'status': 'R4_SOURCE_AND_PUBLISHER_FIXED_NOT_EXECUTED', 'source_files': len(source),
                      'publisher_files': len(publisher), 'spec_id': json.loads(source['release/RELEASE.json'])['spec_id']}))
