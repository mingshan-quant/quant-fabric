"""At most three already-sourced public npm candidates; no package execution.

Exact cache-key lookups only, no cache/npm/version enumeration. Download caps:
metadata512KiB, archive2MiB, gzip output16MiB, package.json256KiB, HTTP20s.
Artifacts are create-only in this directory. Stop on first exact byte match.
"""
import base64
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import ssl
import tarfile
import time
import urllib.parse
import urllib.request

BASE = Path(__file__).resolve().parent
WORK = BASE.parents[1]
TARGET = '0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac'
CANDIDATES = ('0.2.1-alpha.1', '0.2.0-rc.2', '0.1.5-rc.1')
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def save(name, raw):
    with (BASE/name).open('xb') as stream:
        stream.write(raw)
    return {'path': name, 'bytes': len(raw), 'sha256': sha(raw)}


def bounded_file(path, cap):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > cap:
        raise ValueError('cache_file_unavailable_or_bounded')
    with path.open('rb') as stream:
        data = stream.read(cap+1)
    if len(data) > cap:
        raise ValueError('cache_read_bound')
    return data


def cache_exact(url, cap):
    root = Path.home()/'.npm/_cacache'
    key = 'make-fetch-happen:request-cache:' + url
    hashed = sha(key.encode())
    index = root/'index-v5'/hashed[:2]/hashed[2:4]/hashed[4:]
    if not index.exists():
        return None, {'key': key, 'status': 'EXACT_KEY_NOT_PRESENT_NO_ENUMERATION'}
    data = bounded_file(index, 256*1024)
    for line in reversed(data.splitlines()):
        if b'\t' not in line:
            continue
        record = json.loads(line.split(b'\t', 1)[1])
        if record.get('key') != key:
            continue
        integrity = record.get('integrity', '')
        algorithm, encoded = integrity.split('-', 1)
        if algorithm != 'sha512':
            raise ValueError('cache_integrity_algorithm')
        digest = base64.b64decode(encoded, validate=True)
        hexed = digest.hex()
        body = bounded_file(root/'content-v2/sha512'/hexed[:2]/hexed[2:4]/hexed[4:], cap)
        if hashlib.sha512(body).digest() != digest:
            raise ValueError('cache_integrity_mismatch')
        return body, {'key': key, 'status': 'HASH_VERIFIED_CACHE_HIT', 'integrity': integrity}
    return None, {'key': key, 'status': 'EXACT_RECORD_NOT_PRESENT'}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        raise ValueError('redirect_not_authorized')


def fetch(url, cap):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc != 'registry.npmjs.org':
        raise ValueError('official_registry_only')
    body, cache = cache_exact(url, cap)
    if body is not None:
        return body, {'url': url, 'cache': cache, 'downloaded': False}
    context = ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(certifi.where())
    except ImportError:
        pass
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(url, headers={'Accept-Encoding': 'identity', 'User-Agent': 'qf-public-byte-match/1'})
    with opener.open(request, timeout=20) as response:
        if response.status != 200 or response.getheader('Content-Encoding') not in (None, 'identity'):
            raise ValueError('unexpected_response')
        declared = response.getheader('Content-Length')
        if declared is not None and int(declared) > cap:
            raise ValueError('download_content_length_bound')
        raw = response.read(cap+1)
        if len(raw) > cap:
            raise ValueError('download_byte_bound')
        return raw, {'url': url, 'http_status': response.status, 'cache': cache,
                     'downloaded': True, 'content_type': response.getheader('Content-Type'),
                     'etag': response.getheader('ETag'), 'content_length': declared}


def package_json(archive):
    with gzip.GzipFile(fileobj=io.BytesIO(archive)) as stream:
        unpacked = stream.read(16*1024*1024+1)
    if len(unpacked) > 16*1024*1024:
        raise ValueError('unpacked_bound')
    found = []
    with tarfile.open(fileobj=io.BytesIO(unpacked), mode='r:') as bundle:
        for number, member in enumerate(bundle):
            if number > 4096:
                raise ValueError('member_count_bound')
            if member.name == 'package/package.json':
                if not member.isfile() or member.size > 256*1024:
                    raise ValueError('package_member_bound_or_type')
                found.append(bundle.extractfile(member).read(256*1024+1))
    if len(found) != 1:
        raise ValueError('package_member_not_unique')
    return found[0]


def main():
    started = time.monotonic()
    source = WORK.parent/'freqtrade-upgrade-capacity-20261007/harness-official-20261008/OFFICIAL.json'
    original = WORK.parent/'freqtrade-upgrade-capacity-20261007/qf-ft-upgrade-capacity-20261007-harness-recon-001-567d37fe0626588d478af6699978803b611c6825af9da7bd8eccc45404e9c320.json'
    source_raw, original_raw = source.read_bytes(), original.read_bytes()
    known = json.loads(source_raw)
    assert known['official']['release'] == CANDIDATES[0]
    assert known['official']['npmDistTags']['latest'] == CANDIDATES[1]
    assert json.loads(original_raw)['routing']['dsh_version'] == CANDIDATES[2]
    result = {'schema': 'qf_public_package_exact_match_v1', 'observed_utc': datetime.now(timezone.utc).isoformat(),
              'target': {'bytes': 7333, 'sha256': TARGET}, 'candidates_limit': 3,
              'source_refs': [{'path': str(source), 'sha256': sha(source_raw)},
                              {'path': str(original), 'sha256': sha(original_raw)}],
              'candidates': [], 'match': None, 'Provider_calls': 0, 'Windows_calls': 0,
              'package_execution': False, 'install': False, 'source_modified': False}
    for version in CANDIDATES:
        row = {'version_candidate_from_fixed_source': version}
        result['candidates'].append(row)
        if time.monotonic()-started > 180:
            row['status'] = 'LOCAL_TIME_BOUND'; break
        try:
            url = 'https://registry.npmjs.org/@deepseek-ai%2fdsh/' + version
            raw, receipt = fetch(url, 512*1024)
            row['metadata'] = save(version+'.metadata.json', raw)
            row['metadata_fetch'] = receipt
            metadata = json.loads(raw)
            if metadata.get('name') != '@deepseek-ai/dsh' or metadata.get('version') != version:
                raise ValueError('registry_candidate_identity')
            dist = metadata['dist']
            expected_url = 'https://registry.npmjs.org/@deepseek-ai/dsh/-/dsh-'+version+'.tgz'
            if dist['tarball'] != expected_url:
                raise ValueError('tarball_url_identity')
            archive, receipt = fetch(expected_url, 2*1024*1024)
            row['archive'] = save(version+'.tgz', archive)
            row['archive_fetch'] = receipt
            sri = 'sha512-'+base64.b64encode(hashlib.sha512(archive).digest()).decode()
            if sri != dist['integrity'] or hashlib.sha1(archive).hexdigest() != dist['shasum']:
                raise ValueError('registry_archive_integrity')
            row['dist_integrity_verified'] = sri
            body = package_json(archive)
            row['package_json'] = save(version+'.package.json', body)
            meta = json.loads(body)
            row['fields'] = {key: meta.get(key) for key in ('name', 'version', 'bin')}
            row['status'] = 'EXACT_BYTE_MATCH' if len(body) == 7333 and sha(body) == TARGET else 'NOT_MATCHED'
            if row['status'] == 'EXACT_BYTE_MATCH':
                result['match'] = {'version': version, 'fields': row['fields'], 'package_json': row['package_json'],
                    'metadata_url': url, 'tarball_url': expected_url,
                    'basis': 'ACTUAL_WORKER_OBSERVED_SHA256_AND_SIZE_EQUALS_OFFICIAL_TARBALL_MEMBER_RAW_BYTES',
                    'native_entry_or_dependency_qualification': False}
                break
        except Exception as exc:
            row.update(status='PUBLIC_RETRIEVAL_OR_VALIDATION_FAILED', error_type=type(exc).__name__,
                       error=str(exc)[:200])
    result['status'] = 'MATCHED_METADATA_RECOVERED_NOT_RUNTIME_ACCEPTANCE' if result['match'] else 'NO_EXACT_MATCH_ESTABLISHED'
    result['elapsed_seconds'] = round(time.monotonic()-started, 3)
    record = save('RESULT.json', (json.dumps(result, ensure_ascii=False, indent=2)+'\n').encode())
    print(json.dumps({'status': result['status'], 'match': result['match'], 'record': record,
                      'candidates_attempted': len(result['candidates'])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
