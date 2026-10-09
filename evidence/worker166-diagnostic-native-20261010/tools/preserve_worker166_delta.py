"""Plan a small exact166 evidence set; only Main's explicit output mode writes.

Default/--plan: read pinned local files and print counts/hash, without writes.
--output NEW_DIR --expected-index-sha256 SHA: create-only selected evidence.
No Git commands, SSH, remote reads, package extraction, import of Worker code,
binding, publication, task dispatch or Provider calls.
"""
import argparse
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
REVIEWER = '01a11fe6-f320-7201-a0bc-0c8488badc91'
MAX_FILE = 64*1024
MAX_TOTAL = 256*1024
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode()

CATALOGS = {
    'package': ('worker166-diagnostic-candidate', 'd97b11f095c517fd3b673b5c12db922f85379e461adca3bb8ec197492fb76e78'),
    'publisher': ('worker166-publisher-candidate', 'af5551ab4ab09965b9a470743d602b5440263e33db3b6721f8a79aafad21e642'),
    'caller': ('worker166-d-once', 'cba6f98c4e1dd897b13b98651e2540d6f45c74ae9798c7faabc3b45736692679'),
    'binding': ('worker166-activation-binding-preparation', '20d610c10c12e95ca1c7fd46cb8287c238c02fc99a110a39034a95b4555727bc'),
    'source-history': ('worker165-D-failure-diagnostic', 'e320009b94734422dd4396715817d61da37ec6730d7291146aadffa0e6672d3d'),
}

# Explicit selection only: no recursive copying or reading of excluded binaries.
SELECTION = {
    'package': ('MANIFEST.json', 'BUILD_RESULT.json', 'build_candidate.py',
                'AFFECTED_DELTA.patch', 'DIAGNOSTIC_PINS.NOT_ISSUED.json', 'RESULT.json',
                'runtime/qf_d_readonly_bootstrap.py'),
    'publisher': ('MANIFEST.json', 'publish_worker166.py', 'PUBLISHER_DELTA.patch',
                  'REVIEW_REQUIREMENTS.json', 'RESULT.json'),
    'caller': ('MANIFEST.json', 'd_once.py', 'collect.py', 'CALLER_DELTA.patch', 'INPUT.json',
               'DEPENDENCIES.json', 'DIAGNOSTIC_TASK.NOT_ISSUED.json', 'original_profile_once.py',
               'REPAIR_LINEAGE.json', 'RESULT.json'),
    'binding': ('MANIFEST.json', 'build_binding.py', 'RETURN_TO_MAIN.md', 'RESULT.json', 'TEST_RESULT.json'),
    'source-history': ('RESULT.json',),
}

DIRECT = (
    ('worker165-D-failure-diagnostic-independent-review/RESULT.json', 'review/source-results.json',
     'e9738ecc0d69024e7b0d76be838dcb25f1d02fd281c1922207ca4f4152f09989'),
    ('worker165-D-failure-diagnostic-independent-review/TEST_RESULTS.json', 'review/source-tests.json',
     'b7bc5b3f777070ba2c8deba2984bf57aaa28809cf1b640c22e35334c577356ed'),
    ('worker166-publisher-independent-review/review/bootstrap-results.json', 'review/package-results.json',
     '8bbd4d1b5eb6520a5511e66c23afc288b89daf16b617036eda7294e879561652'),
    ('worker166-diagnostic-independent-review/TEST_RESULTS.json', 'review/package-tests.json',
     'd941fa17f251a04f22beb2aafb20499286837fb9e8cd0130d57ae1450348cb29'),
    ('worker166-publisher-independent-review/review/results.json', 'review/publisher-results.json',
     '1f3356a4ef71b92dde2e22f9f20a1b4c3d96863eceee71921ed88de52f1fa862'),
    ('worker166-publisher-independent-review/TEST_RESULTS.json', 'review/publisher-tests.json',
     '4d656211ccc1f176d447c9e9a8e974d14b646d151918b70372f84424b98e208f'),
    ('worker166-d-once-independent-review/RESULT.json', 'review/caller-prebinding-results.json',
     '711ba53839d1749ae3c9797f78065d66c7c1f2db03b7f4258d46149207069868'),
    ('worker166-d-once-independent-review/TEST_RESULTS.json', 'review/caller-prebinding-tests.json',
     'f898e575590a22005b67035ef1185ba4dff6659bb340e4d2fd3eb237e46e21ee'),
    ('worker166-publication-staging.json', 'native/STAGING_BEFORE_PUBLICATION.json',
     '8c05024855b45d7b907d86a49ce0fd9b77e8afde3a9d93153b206959fb31231b'),
    ('WORKER166_ACTUAL_20261009T165228Z.json', 'native/PUBLISHED_STILL165_20261009T165228Z.json',
     'fd00e187cecf8f2996de33f674083eb55fdf60b93533638feeb4c82b3574f8d5'),
)


def need(ok, code):
    if not ok:
        raise ValueError(code)


def small_read(path, digest=None):
    need(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_FILE, 'plain_small_input:'+path.name)
    raw = path.read_bytes()
    need(len(raw) <= MAX_FILE, 'input_grew:'+path.name)
    need(digest is None or sha(raw) == digest, 'fixed_identity:'+path.name)
    return raw


def plan():
    files, rows, catalogs = {}, [], {}
    def select(origin, name, digest=None, size=None):
        part = Path(name)
        need(not part.is_absolute() and '..' not in part.parts and 'fixed' not in part.parts,
             'unsafe_selection_path')
        need(part.suffix not in {'.zip', '.whl'} and name not in files, 'excluded_or_duplicate_selection')
        raw = small_read(B/origin, digest)
        need(size is None or len(raw) == size, 'selected_size:'+name)
        files[name] = raw
        rows.append({'path': name, 'origin': origin, 'bytes': len(raw), 'sha256': sha(raw)})
    for key, (directory, digest) in CATALOGS.items():
        raw = small_read(B/directory/'MANIFEST.json', digest)
        catalog = json.loads(raw)
        indexed = {row['path']: row for row in catalog['files']}
        need(len(indexed) == len(catalog['files']), 'duplicate_catalog_member')
        catalogs[key] = indexed
        for member in SELECTION[key]:
            row = {'sha256': digest, 'bytes': len(raw)} if member == 'MANIFEST.json' else indexed[member]
            destination = key+'/'+member
            if member == 'runtime/qf_d_readonly_bootstrap.py':
                destination = 'source/qf_d_readonly_bootstrap.py'
            select(directory+'/'+member, destination, row['sha256'], row.get('bytes', row.get('size_bytes')))
    for origin, destination, digest in DIRECT:
        select(origin, destination, digest)
    # The genuine package review carrier and its original are identical; keep one.
    package_original = 'worker166-diagnostic-independent-review/RESULT.json'
    need(small_read(B/package_original, DIRECT[2][2]) == files['review/package-results.json'], 'package_review_alias')
    select(Path(__file__).name, 'tools/preserve_worker166_delta.py')

    reviews = {name: json.loads(files[path]) for name, path in (
        ('source', 'review/source-results.json'), ('package', 'review/package-results.json'),
        ('publisher', 'review/publisher-results.json'), ('caller', 'review/caller-prebinding-results.json'))}
    need(all(value['reviewer_thread_id'] == REVIEWER for value in reviews.values()), 'real_review_holder')
    need(reviews['source']['verdict'] == 'LIMITED_GO_DIAGNOSTIC_SOURCE_DELTA_NOT_RELEASE', 'source_review_scope')
    need(reviews['package']['verdict'] == 'LIMITED_GO_FIXED166_DIAGNOSTIC_PACKAGE_BINDING', 'package_review_scope')
    need(reviews['publisher']['verdict'] == 'QUALIFIED_FIXED_WORKER_NATIVE_D_READONLY_BOOTSTRAP', 'publisher_review_scope')
    need(reviews['caller']['verdict'] == 'LIMITED_GO_SOURCE_ONLY_NOT_READY_GENERATION'
         and reviews['caller']['generation'] is None and reviews['caller']['dispatch_qualified'] is False,
         'unbound_caller_not_execution_qualification')
    build = json.loads(files['package/BUILD_RESULT.json'])
    for name in ('package', 'publisher'):
        need(reviews[name]['package_sha256'] == build['package_sha256']
             and reviews[name]['source_hash'] == build['source_hash']
             and reviews[name]['manifest_identity_hash'] == build['manifest_identity_hash'], 'review_package_link')
    need(reviews['publisher']['bootstrap_review_sha256'] == sha(files['review/package-results.json']), 'review_carrier_link')
    native = json.loads(files['native/PUBLISHED_STILL165_20261009T165228Z.json'])
    publication_raw = native['publication_raw_utf8'].encode()
    need(sha(publication_raw) == native['publication_sha256'], 'original_publication_raw')
    publication = json.loads(publication_raw)
    need(publication['phase'] == 'PUBLISHED_PENDING_NATIVE_ACTIVATION'
         and publication['package_sha256'] == build['package_sha256'], 'published_fixed166_identity')
    need(native['worker']['worker_version'] == '1.1.23.165'
         and native['worker']['runtime_instance_id'] == 'ecc31737e15047e3b30515d6ea3a8657', 'fixed_historical_observation')
    dependencies = json.loads(files['caller/DEPENDENCIES.json'])
    need(dependencies['fixed_generation'] is None, 'unbound_history_required')
    exclusions = [{**catalogs['package'][name], 'reason': reason} for name, reason in (
        ('prepared/local-worker-client_windows_v1.1.23.166.zip', 'Binary retained on original Hub; no ZIP copied or read by helper'),
        ('prepared/local-worker-client_windows_v1.1.23.166_manifest.json', '103KB inherited release metadata retained on Hub; exact raw/canonical hashes and builder retained'),
        ('runtime/local_worker_client.py', 'Full682KB Worker omitted; exact VERSION-only delta and resulting source hash retained'))]
    files['README.md'] = (
        '# Worker166 small immutable engineering evidence\n\n'
        'Start with MANIFEST.json: exact files/origins/hashes, review boundaries and historical state.\n'
        'package/: adopted165 ->166 builder, two-member patch, pins and hash inventories.\n'
        'source/: exact reviewed stage/code bootstrap. source-history/: original165 failure stays UNKNOWN.\n'
        'publisher/: exact166 CAS publisher and delta; review/publisher-results.json is genuine Faraday review.\n'
        'caller/: exact reviewed unbound166 caller/collector, params, dependency pins and lineage.\n'
        'binding/: prepared helper only, not executed activation binding or a generation receipt.\n'
        'review/: genuine source/package/publisher/prebinding receipts plus compact test results.\n'
        'native/: original00:52BJT snapshot contains actual publication and still165 Worker observation.\n'
        'The staging receipt predates publication; its false flags are history, not current status.\n\n'
        'At the pinned2026-10-09T16:52:28UTC observation,166 is PUBLISHED_PENDING_NATIVE_ACTIVATION.\n'
        'No166 generation, caller execution, native D success or2GB-window qualification is asserted.\n'
        'Later activation must be a separate immutable increment, never a rewrite of these facts.\n\n'
        'Rebuild requires adopted165 ZIP7206d08b... and its07c1e600... release manifest plus the\n'
        'original CLI/common source pins. Those binary/original resources are references, not bundled here.\n'
        'No fixed tree, ZIP, wheel, complete Worker,103KB release manifest or large log is copied.\n'
        'This folder is evidence, not a deployable package or an independently issued new grant.\n'
        'Main alone chooses the Git destination, reviews and commits; this helper never invokes Git/SSH.\n').encode()
    rows.append({'path': 'README.md', 'origin': 'generated_navigation_from_pinned_records',
                 'bytes': len(files['README.md']), 'sha256': sha(files['README.md'])})
    index = {'schema': 'worker166_small_exact_evidence_index_v1',
        'scope': 'stage/code diagnostic release166; original165 failure retained; no Cloud/DSH change',
        'files': sorted(rows, key=lambda row: row['path']),
        'selected_file_count': len(rows), 'selected_file_bytes': sum(row['bytes'] for row in rows),
        'source_manifests': {key: {'path': path+'/MANIFEST.json', 'sha256': digest}
                             for key, (path, digest) in CATALOGS.items()},
        'review_verdicts': {key: {'verdict': value['verdict'], 'reviewer_thread_id': value['reviewer_thread_id']}
                             for key, value in reviews.items()},
        'package_review_alias_not_duplicated': {'path': package_original,
            'carrier': DIRECT[2][0], 'sha256': DIRECT[2][2], 'preserved_as': 'review/package-results.json'},
        'release': {key: build[key] for key in ('package_sha256', 'package_bytes', 'manifest_sha256',
                    'manifest_identity_hash', 'source_hash', 'bootstrap_sha256', 'diagnostic_pins_sha256',
                    'descriptor_sha256', 'policy_sha256', 'base165_package_sha256', 'base165_manifest_sha256')},
        'package_on_Hub': '/opt/quant-fabric/11_packages/local-worker-client_windows_v1.1.23.166.zip',
        'snapshot_not_live_state': {'observed_utc': native['observed_utc'],
            'publication_phase': publication['phase'], 'published_utc': publication['finished_utc'],
            'publication_sha256': native['publication_sha256'], 'observed_worker_version': '1.1.23.165',
            'observed165_generation': native['worker']['runtime_instance_id'], 'actual166_generation': None,
            'binding_helper_executed': False, 'D166_dispatched': False, 'D_window_qualified': False},
        'excluded_large_exact_items': exclusions,
        'other_exclusions': ['fixed/prebinding trees', 'tzdata wheel', 'large/raw test logs',
                              'prior full Worker/CLI histories already pinned by original evidence'],
        'reconstruction_not_standalone': True, 'Main_only_integration': True,
        'new_review_or_Hermes_signature_issued': False, 'Provider_calls_by_helper': 0}
    index_raw = encode(index)
    files['MANIFEST.json'] = index_raw
    need(sum(map(len, files.values())) <= MAX_TOTAL, 'small_evidence_total_bound')
    summary = {'mode': 'READ_ONLY_PLAN', 'selected_files': len(rows), 'selected_bytes': index['selected_file_bytes'],
        'total_files_with_index': len(files), 'total_bytes_with_index': sum(map(len, files.values())),
        'index_bytes': len(index_raw), 'index_sha256': sha(index_raw),
        'helper_sha256': sha(files['tools/preserve_worker166_delta.py']),
        'repo_written': False, 'commit_or_SSH_called': False, 'generation166': None}
    return files, summary


def write_create_only(output, files):
    output = output.absolute()
    need(not output.is_symlink() and all(not p.is_symlink() for p in output.parents), 'output_symlink')
    if output.exists():
        need(output.is_dir(), 'output_not_directory')
        existing = {p.relative_to(output).as_posix() for p in output.rglob('*') if p.is_file()}
        need(existing <= set(files), 'unowned_output_files')
    for name, raw in files.items():
        path = output/name
        need(not path.is_symlink() and all(not p.is_symlink() for p in path.parents), 'output_symlink')
        if path.exists():
            need(path.is_file() and path.read_bytes() == raw, 'create_only_conflict:'+name)
    for name, raw in files.items():
        path = output/name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            with path.open('xb') as stream:
                stream.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--plan', action='store_true')
    mode.add_argument('--output', type=Path)
    parser.add_argument('--expected-index-sha256')
    args = parser.parse_args()
    files, summary = plan()
    if args.output is not None:
        need(args.expected_index_sha256 == summary['index_sha256'], 'explicit_fixed_plan_sha_required')
        write_create_only(args.output, files)
        summary.update(mode='CREATE_ONLY_EVIDENCE_WRITTEN_BY_CALLER', output=str(args.output), repo_written='CALLER_SELECTED_DESTINATION')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
