#!/usr/bin/env python3
"""Offline 138 -> 139 packaging definition; no publication, imports or execution of Worker.

Main runs only after collector authoring and independent review:
  python3 -B build_worker139.py --build --repo /absolute/main-docs \
      --collector-sha256 EXACT_REVIEWED_SHA256

Outputs are three NEW immutable files beside this script. Existing or partial
outputs cause refusal, not overwrite/cleanup. No repo files are written.
Only the client VERSION and reviewed collector bytes change. All manifest policy
fields (including historical zip_sha256) remain inherited verbatim as JSON values;
package_hash, not the historical zip_sha256, identifies the new archive.
Supplying a digest binds bytes, not independent acceptance or deployment authority.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile


BASE_NAME = 'local-worker-client_windows_v1.1.23.138'
NEW_NAME = 'local-worker-client_windows_v1.1.23.139'
BASE_PACKAGE_SHA = 'c0304fcc47a4983c3fc7a289599ccbfcff78b5efe56e6984a4ad5b0d36b46aba'
BASE_MANIFEST_SHA = '11d5a164dd87ca723ac43b7b3e1f6b4d616a112cd3e47733ffeba9af5c0e0aeb'
BASE_MANIFEST_IDENTITY = '4ccc0487a4c13d18f388d4618c1ced8443efd742ae7b7941b4c6f513b5a83336'
BASE_SOURCE_SHA = 'b76714fcc84d60a7a8fb3757d6d2c7b57b0096542d9d57ac73ed9654fcf4182e'
CLIENT = 'local_worker_client.py'
COLLECTOR = 'qf_freqtrade_candidate_observation.py'
CHANGED_MEMBERS = {CLIENT, COLLECTOR}
# These nine are frozen package inputs, not runtime/worker source files.
ARCHIVE_ONLY = {
    'JOIN_LOCAL_01.txt', 'cloud_hub_worker_ca.pem',
    'freqtrade-staged/original-install-receipt.json',
    'freqtrade-staged/original-install-request.json',
    'freqtrade-staged/project.patch', 'freqtrade-staged/source-manifest.json',
    'freqtrade-staged/source.zip', 'freqtrade_staged_upgrade_policy.json',
    'qf_research_profile_pins.json',
}
MANIFEST_CHANGES = {
    'worker_version', 'current_worker_version', 'generated_at', 'package_hash',
    'package_size_bytes', 'source_hash', 'download_url', 'files',
}
READ_LIMIT = 8 * 1024 * 1024


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def read_regular(path):
    need(path.is_absolute() and path.resolve() == path, 'physical_absolute_input_required')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1
             and st.st_size <= READ_LIMIT, 'bounded_regular_input_required')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            body = stream.read(READ_LIMIT + 1)
        need(len(body) <= READ_LIMIT, 'input_too_large')
        return body
    finally:
        os.close(fd)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_new(path, body):
    # O_EXCL also rejects dangling symlinks; partial outputs are retained on error.
    with path.open('xb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(path.parent)


def build(repo, collector_sha):
    need(re.fullmatch(r'[0-9a-f]{64}', collector_sha) is not None, 'exact_collector_sha_required')
    need(repo.is_absolute() and repo.resolve() == repo and repo.is_dir(), 'physical_repo_required')
    out = Path(__file__).resolve().parent
    targets = [out / (NEW_NAME + '.zip'), out / (NEW_NAME + '_manifest.json'),
               out / 'worker139-candidate-build.json']
    need(all(not os.path.lexists(p) for p in targets), 'immutable_139_output_already_exists')
    inputs = {}
    def capture(path):
        body = read_regular(path)
        inputs[path] = body
        return body

    archive = capture(out / (BASE_NAME + '.zip'))
    raw_manifest = capture(out / (BASE_NAME + '_manifest.json'))
    need(sha(archive) == BASE_PACKAGE_SHA and len(archive) == 1281870, 'baseline_package_mismatch')
    need(sha(raw_manifest) == BASE_MANIFEST_SHA, 'baseline_manifest_file_mismatch')
    baseline = json.loads(raw_manifest)
    need(sha(canonical(baseline)) == BASE_MANIFEST_IDENTITY, 'baseline_manifest_identity_mismatch')
    need(baseline['package_hash'] == BASE_PACKAGE_SHA
         and baseline['package_size_bytes'] == len(archive)
         and baseline['source_hash'] == BASE_SOURCE_SHA
         and baseline['worker_version'] == baseline['current_worker_version'] == 'V1.1.23.138',
         'baseline_manifest_contract_mismatch')
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        infos = bundle.infolist()
        names = [i.filename for i in infos]
        need(len(names) == len(set(names)) == len({n.casefold() for n in names}) == 38,
             'baseline_member_set_mismatch')
        need(sum(i.file_size for i in infos) <= READ_LIMIT, 'baseline_uncompressed_bound')
        for item in infos:
            path = PurePosixPath(item.filename)
            need(not path.is_absolute() and '..' not in path.parts and '.' not in path.parts
                 and str(path) == item.filename and '\\' not in item.filename
                 and ':' not in item.filename and not item.is_dir()
                 and not stat.S_ISLNK(item.external_attr >> 16), 'unsafe_archive_member')
        original = {name: bundle.read(name) for name in names}
    listed = baseline['files']
    need(len(listed) == 38 and {r['path'] for r in listed} == set(names), 'manifest_members_mismatch')
    for row in listed:
        body = original[row['path']]
        need(sha(body) == row['sha256'] and len(body) == row['size_bytes'], 'manifest_file_identity_mismatch')
    need(sha(original[CLIENT]) == BASE_SOURCE_SHA, 'baseline_client_mismatch')
    old_version = b'VERSION = "1.1.23.138"'
    new_version = b'VERSION = "1.1.23.139"'
    need(original[CLIENT].count(old_version) == 1, 'unique_baseline_version_required')
    client139 = original[CLIENT].replace(old_version, new_version, 1)
    sources = set(names) - ARCHIVE_ONLY
    need(len(sources) == 29 and ARCHIVE_ONLY <= set(names) and CHANGED_MEMBERS <= sources,
         'source_mapping_mismatch')
    worker = repo / 'runtime/worker'
    # Do not silently omit a missing source, new unreviewed file, or linked input.
    actual = {p.name for p in worker.iterdir() if p.name != '__pycache__'}
    need(actual == sources, 'repo_worker_source_set_drift')
    files = dict(original)
    for name in sorted(sources):
        body = capture(worker / name)
        if name == CLIENT:
            need(body in (original[CLIENT], client139), 'client_change_beyond_version')
            files[name] = client139
        elif name == COLLECTOR:
            need(sha(body) == collector_sha and body != original[name], 'reviewed_collector_mismatch')
            files[name] = body
        else:
            need(body == original[name], 'repo_source_drift:' + name)
    need({n for n in names if files[n] != original[n]} == CHANGED_MEMBERS, 'unexpected_member_changes')

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as bundle:
        for item in infos:
            bundle.writestr(copy.copy(item), files[item.filename])
    package = buffer.getvalue()
    with zipfile.ZipFile(io.BytesIO(package)) as bundle:
        need(bundle.namelist() == names and all(bundle.read(n) == files[n] for n in names),
             'candidate_roundtrip_mismatch')
    manifest = copy.deepcopy(baseline)
    manifest.update(worker_version='V1.1.23.139', current_worker_version='V1.1.23.139',
                    generated_at=datetime.now(timezone.utc).isoformat(),
                    package_hash=sha(package), package_size_bytes=len(package),
                    source_hash=sha(client139),
                    download_url='https://47.239.19.85:18080/api/package/' + targets[0].name)
    for row in manifest['files']:
        if row['path'] in CHANGED_MEMBERS:
            body = files[row['path']]
            row.update(size_bytes=len(body), sha256=sha(body))
    need(set(manifest) == set(baseline)
         and all(manifest[k] == baseline[k] for k in baseline if k not in MANIFEST_CHANGES),
         'manifest_policy_drift')
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode()
    receipt = {
        'schema': 'qf_worker_candidate_build_v1', 'version': '1.1.23.139',
        'package_path': str(targets[0]), 'manifest_path': str(targets[1]),
        'package_sha256': sha(package), 'manifest_sha256': sha(manifest_bytes),
        'manifest_identity_hash': sha(canonical(manifest)), 'source_hash': sha(client139),
        'baseline_package_sha256': BASE_PACKAGE_SHA,
        'baseline_manifest_sha256': BASE_MANIFEST_SHA,
        'baseline_manifest_identity_hash': BASE_MANIFEST_IDENTITY,
        'collector_sha256': collector_sha, 'bytes': len(package), 'files': 38,
        'changed_members': sorted(CHANGED_MEMBERS), 'unchanged_members': 36,
        'manifest_policy_unchanged': True, 'research_routing_unchanged': True,
        'review_acceptance_inferred': False, 'published': False, 'deployed': False,
    }
    # All validation and construction finish before creating any output.
    need(actual == {p.name for p in worker.iterdir() if p.name != '__pycache__'},
         'source_set_changed_during_build')
    need(all(read_regular(path) == body for path, body in inputs.items()), 'input_changed_during_build')
    need(all(not os.path.lexists(p) for p in targets), 'immutable_139_output_already_exists')
    for path, body in zip(targets, (package, manifest_bytes,
                                  (json.dumps(receipt, indent=2) + '\n').encode())):
        write_new(path, body)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', action='store_true', help='Explicitly create local candidate artifacts only')
    parser.add_argument('--repo', required=True, type=Path)
    parser.add_argument('--collector-sha256', required=True)
    args = parser.parse_args()
    need(args.build, 'explicit_local_build_required')
    print(json.dumps(build(args.repo, args.collector_sha256), indent=2))


if __name__ == '__main__':
    main()
