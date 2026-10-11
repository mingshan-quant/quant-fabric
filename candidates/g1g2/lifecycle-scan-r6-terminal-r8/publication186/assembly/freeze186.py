"""Freeze this bounded186 candidate and exact dependencies; never issue review."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).absolute().parent
spec = importlib.util.spec_from_file_location('freeze_builder186', HERE / 'build_release186.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


def ref(path):
    raw = b.read(path)
    return dict(path=str(path), size_bytes=len(raw), sha256=b.sha(raw))


def main():
    b.need(not (HERE / 'review/results.json').exists(), 'no_author_self_review')
    tests = json.loads(b.read(HERE / 'SELFTEST_R2.json'))
    b.need(tests['success'] and tests['tests_run'] == 8 and not tests['audit_denials'], 'author_checks')
    b.need(tests['test_source_sha256'] == b.sha(b.read(HERE / 'test_release186.py')) and
           tests['builder_sha256'] == b.sha(b.read(HERE / 'build_release186.py')), 'tested_source')
    stamp = json.loads(b.read(HERE / 'BUILD_STAMP.json'))['generated_at']
    outputs, _ = b.compose(stamp)
    for name, raw in outputs.items():
        b.need(b.read(HERE / name) == raw, 'rebuild:' + name)
    refs = [ref(b.SOURCE / n) for n in ('MANIFEST.json', 'RECEIVED.json', b.REVIEW_PATH,
        b.DELTA_PATH, b.CONTRACT_PATH, b.DELIVERY_PATH, 'review/terminal-r8/fixture.py')]
    mod = b
    while hasattr(mod, 'original'):
        refs.append(ref(Path(mod.original.__file__)))
        mod = mod.original
    refs.extend(ref(b.BASE / n) for n in ('local-worker-client_windows_v1.1.23.185.zip',
        'local-worker-client_windows_v1.1.23.185_manifest.json', 'FIXED_CONFIG_RELEASE_BOUND.json',
        'test_release185.py', 'SELFTEST.json'))
    refs.append(ref(b.original.SOURCE / b.original.BRANCH_PATH))
    b.create(HERE / 'CLOSURE_INPUTS.json', b.encode(dict(
        external_originals_not_copied=refs,
        manifest_binds_all_242_source_files=True,
        effect='read/import pure builder and offline test definitions only; no old main/compose',
        source_reviews_not_promoted_to_native=True)))
    identity = json.loads(b.read(HERE / 'BUILD_IDENTITY.json'))
    ret = dict(state='FIXED186_CANDIDATE_REQUIRES_POPPER_PACKAGE_PUBLICATION_REVIEW',
        identity=identity, build_identity=ref(HERE / 'BUILD_IDENTITY.json'),
        publisher=ref(HERE / 'publish_worker186.py'),
        release_identity=ref(HERE / 'RELEASE_IDENTITY.json'),
        publisher_binding=ref(HERE / 'binding-delta-MANIFEST.json'),
        caller_config=ref(HERE / 'FIXED_CONFIG_RELEASE_BOUND.json'),
        author_tests=ref(HERE / 'SELFTEST_R2.json'),
        source_review=ref(b.SOURCE / b.REVIEW_PATH),
        instructions=ref(HERE / 'MAIN_ENTRYPOINTS_AND_RECOVERY.txt'),
        source_delta_sufficient=True, code_contract_mismatch=None,
        actual_generation=None, publication=False, dispatch=False, Provider=False,
        native_Windows=False, research_grant=False, first_adopt=False, FT_switch=False,
        old185_task7565='FAILED_PRESERVED_NO_REPLAY',
        next='Popper exact package+publisher review; Main alone fresh185/name-occupancy/CAS publication; Nietzsche actual-native caller/collector later, no guessed generation.')
    b.create(HERE / 'RETURN_TO_MAIN.json', b.encode(ret))
    paths = sorted(p for p in HERE.rglob('*') if p.is_file() and p.name not in ('build.lock', 'FREEZE.json'))
    b.need(all('main-transport' not in p.parts and '__pycache__' not in p.parts for p in paths),
           'no_transport_or_cache')
    rows = [dict(ref(p), path=str(p.relative_to(HERE))) for p in paths]
    result = dict(schema='offline_worker186_composition_freeze_v1',
        qualification='AUTHOR_CANDIDATE_NOT_PUBLICATION_OR_NATIVE_GO',
        files=len(rows), bytes=sum(r['size_bytes'] for r in rows), members=rows)
    b.create(HERE / 'FREEZE.json', b.encode(result))
    print(json.dumps(dict(freeze=ref(HERE / 'FREEZE.json'), identity=identity, tests=8,
                          publisher=ret['publisher'], new_files=len(rows))))


if __name__ == '__main__':
    main()

