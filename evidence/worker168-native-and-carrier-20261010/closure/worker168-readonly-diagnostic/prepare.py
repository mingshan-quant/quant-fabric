"""Local create-only Worker168 root diagnostic integration; never publish or dispatch."""
import argparse
import ast
import copy
from datetime import datetime, timezone
import difflib
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import zipfile

HERE = Path(__file__).resolve().parent
CONT = HERE.parent
OLD = CONT / 'worker167-D-temp-candidate/built-canary-r2'
CALLER = CONT / 'worker167-d-once-bound'
VERSION = '1.1.23.168'
TASK = 'qf-worker168-D-readonly-20261010-001'
PACKAGE = 'local-worker-client_windows_v1.1.23.168.zip'
OLD_ZIP = '2c8cef9e13bd8a4cede4d809e57ca9aac2b3ef97dad27f5c685bba2a69f67b34'
OLD_META = 'b55cac176da330c326a0f64737277efa90665652e98ebc64be7dac04211965ec'
OLD_SOURCE = '5ed8620fb937bdd8ff9118b96f6667b3c543d65006c0b6e14e701003f5a5ef8d'
OLD_ID = '2c19b111ebac1323b476e4f41ce7359d50d8cbb2484cc0ffaaa64f3207d91e96'
OLD_GENERATION = '99fd948a049b48cebb61a52ed9ddf344'
SAMPLER = '4da46949a21967e830396814dff0ecc6c3e68640554f15595b268576886a4865'
REVIEW = '2f6996062c870a223b5b49d3032dfa9fa31238b409935ea9418d12bf89fe409f'
SCOPE = 'native_D_root_readonly_diagnostic_only'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, ensure_ascii=True, indent=2)+'\n').encode()
identity = lambda value: sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())


def need(ok, code):
    if not ok:
        raise ValueError(code)


def read(path, expected=None):
    need(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1
         and path.stat().st_size <= 8*1024*1024, 'plain_bounded_input')
    raw = path.read_bytes()
    need(expected is None or sha(raw) == expected, 'fixed_input_drift:'+path.name)
    return raw


def save(name, raw):
    path = HERE / name
    need(path.is_relative_to(HERE) and '..' not in Path(name).parts, 'output_scope')
    need(all(not p.is_symlink() for p in (path, *path.parents)), 'output_symlink')
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        need(read(path) == raw, 'create_only_conflict:'+name)
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def rows(files):
    return [{'path': n, 'bytes': len(raw), 'sha256': sha(raw)} for n, raw in sorted(files.items())]


def replace_once(text, old, new):
    need(text.count(old) == 1, 'mechanical_preimage_count:'+old[:60])
    return text.replace(old, new, 1)


def constants(text, values):
    tree = ast.parse(text)
    lines = text.splitlines(True)
    for name, value in values.items():
        nodes = [n for n in tree.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
        need(len(nodes) == 1 and nodes[0].lineno == nodes[0].end_lineno, 'one_line_constant:'+name)
        lines[nodes[0].lineno-1] = name+' = '+repr(value)+'\n'
    return ''.join(lines)


def source_inputs():
    oldzip = read(OLD/'prepared/local-worker-client_windows_v1.1.23.167.zip', OLD_ZIP)
    meta = json.loads(read(OLD/'prepared/local-worker-client_windows_v1.1.23.167_manifest.json', OLD_META))
    need(identity(meta) == OLD_ID and meta['source_hash'] == OLD_SOURCE, 'old_identity')
    with zipfile.ZipFile(io.BytesIO(oldzip)) as z:
        infos, comment = z.infolist(), z.comment
        need(len(infos) == 90 and len({i.filename.casefold() for i in infos}) == 90, 'original_inventory')
        before = {}
        for i in infos:
            p = PurePosixPath(i.filename)
            need(not p.is_absolute() and '..' not in p.parts and ':' not in i.filename
                 and '\\' not in i.filename and i.file_size <= 4*1024*1024, 'member_path_bound')
            before[i.filename] = z.read(i)
    need({r['path'] for r in meta['files']} == set(before), 'inventory_set')
    for r in meta['files']:
        need(len(before[r['path']]) == r['size_bytes'] and sha(before[r['path']]) == r['sha256'], 'member_pin')
    review = read(CONT/'worker-d-sampler-r2-independent-review-r2/RESULT.json', REVIEW)
    rv = json.loads(review)
    need(rv['source_scope_qualified'] is True and rv['blocking_findings'] == []
         and rv['candidate_sampler_sha256'] == SAMPLER, 'actual_sampler_review')
    files = dict(before)
    files['local_worker_client.py'] = replace_once(before['local_worker_client.py'].decode(),
        'VERSION = "1.1.23.167"', 'VERSION = "1.1.23.168"').encode()
    files['qf_d_storage/sampler.py'] = read(CONT/'worker-d-sampler-r2/runtime/qf_d_storage/sampler.py', SAMPLER)
    for n in ('local_worker_client.py', 'qf_d_storage/sampler.py'):
        ast.parse(files[n])
    return meta, infos, comment, before, files, review


def pack(infos, comment, files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.comment = comment
        for info in infos:
            z.writestr(copy.copy(info), files[info.filename])
    return buffer.getvalue()


def prepare(stamp):
    need(datetime.fromisoformat(stamp.replace('Z', '+00:00')).utcoffset() == timezone.utc.utcoffset(None),
         'explicit_UTC_build_time')
    meta, infos, comment, before, files, review = source_inputs()
    package = pack(infos, comment, files)
    old_scope = meta.pop('d_temp_initialization')
    meta.update(worker_version='V'+VERSION, current_worker_version='V'+VERSION,
        manifest_id='local-worker-client_windows_v1_V'+VERSION, generated_at=stamp,
        package_hash=sha(package), zip_sha256=sha(package), source_hash=sha(files['local_worker_client.py']),
        package_size_bytes=len(package), download_url='https://47.239.19.85:18080/api/package/'+PACKAGE,
        files=[{'path': n, 'size_bytes': len(raw), 'sha256': sha(raw)} for n, raw in sorted(files.items())],
        independent_package_acceptance=False)
    meta_raw = encode(meta)
    seed = json.loads(read(OLD/'DIAGNOSTIC_PINS.NOT_ISSUED.json',
        '68681806f3726f5e891b0fce74a23c1df049f4af63a2b4422d2cba0e5a69c18d'))
    seed.update(require_worker_version=VERSION, status='PINS_ONLY_NOT_ISSUED_UNKNOWN_GENERATION')
    seed['params']['D_readonly_bundle_ref'].update(worker_version=VERSION, package_hash=sha(package),
        source_hash=meta['source_hash'], manifest_identity_hash=identity(meta))
    seed_raw = encode(seed)
    result = {'status': 'BUILT_NOT_PUBLISHED_PENDING_INDEPENDENT_INTEGRATION_REVIEW', 'version': VERSION,
        'generated_at': stamp, 'package_sha256': sha(package), 'package_bytes': len(package),
        'manifest_sha256': sha(meta_raw), 'manifest_identity_hash': identity(meta), 'source_hash': meta['source_hash'],
        'sampler_sha256': SAMPLER, 'sampler_review_sha256': REVIEW, 'diagnostic_pins_sha256': sha(seed_raw),
        'policy_sha256': sha(files['d_drive_storage_policy.readonly.json']),
        'descriptor_sha256': sha(files['D_readonly_binding.local-01.json']),
        'bootstrap_sha256': sha(files['qf_d_readonly_bootstrap.py']), 'member_count': 90,
        'changed_members': [n for n in files if files[n] != before[n]], 'unchanged_members': 88,
        'added_members': [], 'removed_members': [], 'generation': None, 'published': False,
        'native_observation_performed': False, 'Provider_calls': 0, 'production_writes': 0,
        'usn_included': False, 'DSH_R3_or_FT_carrier_included': False,
        'new_manifest_omits_prior_maintenance_intent': True, 'prior_maintenance_intent_sha256': identity(old_scope)}
    built = {'prepared/'+PACKAGE: package,
        'prepared/'+PACKAGE.replace('.zip', '_manifest.json'): meta_raw,
        'runtime/local_worker_client.py': files['local_worker_client.py'],
        'runtime/qf_d_storage/sampler.py': files['qf_d_storage/sampler.py'],
        'DIAGNOSTIC_PINS.NOT_ISSUED.json': seed_raw, 'SAMPLER_SOURCE_REVIEW.json': review,
        'BUILD_RESULT.json': encode(result),
        'PRESERVATION.json': encode({'base_zip_sha256': OLD_ZIP, 'base_manifest_sha256': OLD_META,
            'base_source_sha256': OLD_SOURCE, 'base_manifest_identity': OLD_ID,
            'members': [{'path': n, 'before_sha256': sha(before[n]), 'after_sha256': sha(raw),
                         'unchanged': raw == before[n]} for n, raw in sorted(files.items())]})}
    built['AFFECTED_SOURCE.patch'] = ''.join(''.join(difflib.unified_diff(before[n].decode().splitlines(True),
        files[n].decode().splitlines(True), fromfile='fixed167/'+n, tofile='candidate168/'+n))
        for n in result['changed_members']).encode()
    binding = encode({'schema': 'worker168_root_diagnostic_package_binding_v1', 'scope': SCOPE,
        'independent_integration_acceptance': False, 'files': rows(built)})
    for n, raw in built.items():
        save('built/'+n, raw)
    save('built/MANIFEST.json', binding)
    prepare_caller(result, seed_raw)
    prepare_publisher(result, binding, review)
    prepare_activation_helper(result)
    return result


def prepare_caller(result, seed_raw):
    original = read(CALLER/'d_once.py', '08255b89031b2aed99a8765e9710dfd98da4f67ac739165f2e202106e1eedd00').decode()
    caller = original.replace('167', '168')
    # Restore hash constants explicitly after name/version migration.
    caller = constants(caller, {'GENERATION': None, 'PACKAGE': result['package_sha256'],
        'WORKER_SOURCE': result['source_hash'], 'MANIFEST_RAW': result['manifest_sha256'],
        'MANIFEST_ID': result['manifest_identity_hash'], 'SEED_SHA': result['diagnostic_pins_sha256'],
        'COMMON_SHA': '4749222939d3cb1382db254ae031d6bf7b272ac9607d5faf2732ff6a9bdcbfeb',
        'PROFILE_SHA': 'bccb0e53aa5b811ce91f1451492e90b76fdfb58d5ece92f90a7f4db8fffd1995',
        'COLLECTOR_SHA': '1688b66c96dcd40600a42f14cb0184ffca6943c7b58d3bf835593d5a52042549',
        'GATE_SHA': 'e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87'})
    caller = replace_once(caller, "GENERATION not in {", "GENERATION not in {'"+OLD_GENERATION+"', ")
    collect = read(CALLER/'collect.py', '866cdacf5211e35867cf4fca4080847f9c83748fba835092dd02490c265abfbb').decode().replace('worker167', 'worker168')
    collect = replace_once(collect, '\ndef main():',
        '\nMAX_COMPLETE_CAPTURE_BYTES = 32 * 1024 * 1024\n\ndef encode_complete(value):\n'
        '    raw = d.encode(value)\n'
        "    d.need(len(raw) <= MAX_COMPLETE_CAPTURE_BYTES, 'complete_capture_bound_no_field_truncation')\n"
        '    return raw\n\n\ndef main():')
    collect = replace_once(collect, '    raw = d.encode(value)\n    target =', '    raw = encode_complete(value)\n    target =')
    deps = json.loads(read(CALLER/'DEPENDENCIES.json', 'eca61f7eced3078cac2cd9f7e643aa1dc921fe02a99d3617635cbe28cd0d36f1'))
    deps.update(fixed_generation=None, readiness='NOT_READY_GENERATION', frozen_seed_sha256=sha(seed_raw))
    deps.pop('generation_binding_source')
    seed = json.loads(seed_raw)
    payload = {k: seed[k] for k in ('task_type', 'target_node', 'require_worker_version', 'params')}
    payload.update(task_id=TASK, priority=30)
    lineage = {'task_id': TASK, 'new_task_not_retry_of': 'qf-worker167-D-readonly-20261010-001',
        'purpose': 'same eight roots; distinguish missing root/component from unmeasured subset',
        'status': 'NOT_ISSUED_NOT_READY_GENERATION', 'Provider_calls_authorized': 0,
        'research_admission': False, 'missing_roots_mkdir': False}
    values = {'d_once.py': caller.encode(), 'collect.py': collect.encode(), 'DEPENDENCIES.json': encode(deps),
        'INPUT.json': encode(payload), 'DIAGNOSTIC_TASK.NOT_ISSUED.json': seed_raw,
        'REPAIR_LINEAGE.json': encode(lineage), 'original_profile_once.py': read(CALLER/'original_profile_once.py',
            'bccb0e53aa5b811ce91f1451492e90b76fdfb58d5ece92f90a7f4db8fffd1995')}
    for n, raw in values.items():
        if n.endswith('.py'):
            ast.parse(raw)
        save('caller-unbound/'+n, raw)
    save('caller-unbound/MANIFEST.json', encode({'schema': 'worker168_unknown_generation_caller_v1', 'files': rows(values)}))
    for name, old, new in [('CALLER.patch', original, caller), ('COLLECTOR.patch', read(CALLER/'collect.py').decode(), collect)]:
        save('diffs/'+name, ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
            fromfile='fixed167/'+name, tofile='candidate168/'+name)).encode())


def prepare_publisher(result, binding, review):
    original = read(CONT/'worker167-publisher/bound-canary-r2/publish_worker167.py',
        '12d596510837853dd32fe644283c655ee03c21e0123c713ab8e8c539e1143bea').decode()
    text = original.replace('167', '__NEW__').replace('166', '167').replace('__NEW__', '168')
    text = constants(text, {'NEW_ZIP': result['package_sha256'], 'NEW_MANIFEST': result['manifest_sha256'],
        'NEW_SOURCE': result['source_hash'], 'NEW_MANIFEST_IDENTITY': result['manifest_identity_hash'],
        'BINDING_DELTA_MANIFEST': sha(binding), 'OLD_ZIP': OLD_ZIP, 'OLD_MANIFEST': OLD_META,
        'OLD_SOURCE': OLD_SOURCE, 'SCOPE': SCOPE})
    text = text.replace('explicit fixed-D-temp lifecycle maintenance only', 'native D root readonly diagnostic only')
    text = text.replace('QUALIFIED_FIXED_WORKER_D_TEMP_LIFECYCLE_MAINTENANCE', 'QUALIFIED_FIXED_WORKER168_D_READONLY_DIAGNOSTIC')
    text = replace_once(text, '"maintenance_lifecycle_only": True', '"readonly_diagnostic_only": True')
    ast.parse(text)
    save('publisher/publish_worker168.py', text.encode())
    save('publisher/binding-delta-MANIFEST.json', binding)
    save('publisher/review/source-results.json', review)
    save('diffs/PUBLISHER.patch', ''.join(difflib.unified_diff(original.splitlines(True), text.splitlines(True),
        fromfile='fixed167/publish_worker167.py', tofile='candidate168/publish_worker168.py')).encode())
    save('publisher/REVIEW_REQUIREMENTS.NOT_ACCEPTED.json', encode({
        'status': 'AWAIT_ACTUAL_INDEPENDENT_PACKAGE_AND_PUBLISHER_REVIEW',
        'verdict_required': 'QUALIFIED_FIXED_WORKER168_D_READONLY_DIAGNOSTIC', 'scope': SCOPE,
        'package_sha256': result['package_sha256'], 'manifest_sha256': result['manifest_sha256'],
        'source_hash': result['source_hash'], 'manifest_identity_hash': result['manifest_identity_hash'],
        'binding_delta_manifest_sha256': sha(binding), 'publisher_sha256': sha(text.encode()),
        'source_review_sha256': REVIEW, 'review_consumer': 'publish_worker168.py:review_binding',
        'actual_review_file_must_be_created_by_reviewer': 'review/results.json',
        'technical_review_is_not_native_observation_or_Hermes_acceptance': True}))


def prepare_activation_helper(result):
    original = read(CONT/'worker166-activation-binding-preparation/build_binding.py',
        '5a90f4ed4423370f07726b49c2ffe1d04a9a6ae8d9fc7ffb28554b10af6928f3').decode()
    text = original.replace('166', '168')
    text = replace_once(text, "UNBOUND = BASE.parent/'worker168-d-once'", "UNBOUND = BASE/'caller-unbound'")
    text = replace_once(text, "OUTPUT = BASE.parent/'worker168-d-once-bound'", "OUTPUT = BASE/'caller-bound'")
    text = constants(text, {'PREIMAGE': sha(read(HERE/'caller-unbound/MANIFEST.json')),
        'RAW_MANIFEST': result['manifest_sha256'], 'PRIOR_GENERATIONS': (
            '6394497aa9ea43a284bc9cf375392ead', 'ecc31737e15047e3b30515d6ea3a8657', OLD_GENERATION)})
    start = text.index('PINS = {')
    end = text.index('\n}', start)+2
    pins = {'worker_version': VERSION, 'package_hash': result['package_sha256'],
            'runtime_source_hash': result['source_hash'], 'manifest_identity_hash': result['manifest_identity_hash']}
    text = text[:start]+'PINS = '+repr(pins)+text[end:]
    text = replace_once(text, "'local_copy': 'ACTIVATION_ORIGINAL.json'", "'local_copy': 'PRIVATE_NOT_EXPORTED'")
    text = replace_once(text, "files = {'prebinding/MANIFEST.json': (UNBOUND/'MANIFEST.json').read_bytes(),\n             'ACTIVATION_ORIGINAL.json': actual_raw}",
        "files = {'prebinding/MANIFEST.json': (UNBOUND/'MANIFEST.json').read_bytes()}")
    text = text.replace("'retry_of_165001': False", "'retry_of_167001': False")
    ast.parse(text)
    save('bind_activation.py', text.encode())
    save('diffs/ACTIVATION_HELPER.patch', ''.join(difflib.unified_diff(original.splitlines(True), text.splitlines(True),
        fromfile='fixed166/build_binding.py', tofile='candidate168/bind_activation.py')).encode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generated-at', required=True)
    print(json.dumps(prepare(parser.parse_args().generated_at), indent=2))
