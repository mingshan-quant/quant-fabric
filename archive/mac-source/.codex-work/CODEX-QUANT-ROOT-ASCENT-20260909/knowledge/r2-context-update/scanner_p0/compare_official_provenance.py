"""One fixed public release comparison. No execution, extraction or Hub access."""
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import signal
import tarfile
import urllib.parse
import urllib.request

HERE = Path(__file__).resolve().parent
RUNTIME_SHA = '6221bf0c0e3f2478a61d752543f7ea7b1bfef5333309ed6435e697f1b715dca0'
TAG = 'v0.4.1'
ASSET = 'tirith-x86_64-unknown-linux-gnu.tar.gz'
API = 'https://api.github.com/repos/sheeki03/tirith/releases/tags/' + TAG
BASE = 'https://github.com/sheeki03/tirith/releases/download/' + TAG + '/'
HOSTS = {'api.github.com', 'github.com', 'release-assets.githubusercontent.com',
         'objects.githubusercontent.com'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition):
    if not condition:
        raise ValueError('PUBLIC_COMPARISON_BOUND_OR_PIN_FAILED')


class PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        require(parsed.scheme == 'https' and parsed.hostname in HOSTS and
                parsed.username is None and parsed.password is None)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, bound):
    require(url == API or url in (BASE + ASSET, BASE + 'checksums.txt'))
    opener = urllib.request.build_opener(PublicRedirects())
    req = urllib.request.Request(url, headers={'User-Agent':'bounded-tirith-provenance-read'})
    with opener.open(req, timeout=15) as response:
        data = response.read(bound + 1)
    require(len(data) <= bound)
    return data


def main():
    signal.alarm(60)
    stage = 'local_preimage'
    output = {'status':'COMPARISON_NOT_FINISHED','release_tag':TAG,'release_api':API,
              'release_url':'https://github.com/sheeki03/tirith/releases/tag/' + TAG,
              'binary_executions':0,'archive_extractions':0,'ssh_calls':0,
              'signature_verified':False,'historical_install_receipt_verified':False,
              'historical_scanner_root_cause_established':False}
    try:
        raw = (HERE/'runtime_v3.json').read_bytes()
        require(sha(raw) == RUNTIME_SHA)
        runtime = json.loads(raw)
        output['runtime_v3_sha256'] = sha(raw)
        output['observed_binary'] = runtime['binary']
        stage = 'official_release_metadata'
        metadata_raw = fetch(API, 1024 * 1024)
        metadata = json.loads(metadata_raw)
        require(metadata['tag_name'] == TAG)
        assets = {item['name']:item for item in metadata['assets']}
        selected = {name:assets[name] for name in (ASSET, 'checksums.txt')}
        output['release_api_response_sha256'] = sha(metadata_raw)
        output['published_at'] = metadata['published_at']
        output['asset_metadata'] = [{key:item[key] for key in
                                    ('name','size','digest','browser_download_url','created_at','updated_at')}
                                   for item in selected.values()]
        stage = 'official_checksums'
        checksums = fetch(BASE + 'checksums.txt', 65536)
        require('sha256:' + sha(checksums) == selected['checksums.txt']['digest'])
        matches = [line.split() for line in checksums.decode('ascii').splitlines()
                   if len(line.split()) == 2 and line.split()[1] == ASSET]
        require(len(matches) == 1)
        expected = matches[0][0]
        require('sha256:' + expected == selected[ASSET]['digest'])
        output['checksums_sha256'] = sha(checksums)
        output['archive_expected_sha256'] = expected
        stage = 'official_archive'
        archive = fetch(BASE + ASSET, 32 * 1024 * 1024)
        require(len(archive) == selected[ASSET]['size'] and sha(archive) == expected)
        output['archive_sha256'] = sha(archive)
        output['archive_checksum_and_api_digest_match'] = True
        stage = 'bounded_member_hash'
        with gzip.GzipFile(fileobj=io.BytesIO(archive)) as compressed:
            raw_tar = compressed.read(128 * 1024 * 1024 + 1)
        require(len(raw_tar) <= 128 * 1024 * 1024)
        binaries = []
        with tarfile.open(fileobj=io.BytesIO(raw_tar), mode='r:') as tar:
            for index, member in enumerate(tar):
                require(index < 64)
                if member.name.rsplit('/',1)[-1] != 'tirith':
                    continue
                require(member.isfile() and member.size <= 64 * 1024 * 1024 and
                        '..' not in member.name.split('/') and not member.name.startswith('/'))
                with tar.extractfile(member) as stream:
                    binary = stream.read(64 * 1024 * 1024 + 1)
                require(len(binary) == member.size)
                binaries.append({'member_name':member.name,'bytes':len(binary),'sha256':sha(binary),
                                 'archive_uid':member.uid,'archive_gid':member.gid,
                                 'archive_mode':oct(member.mode)})
        require(len(binaries) == 1)
        output['official_binary_member'] = binaries[0]
        matched = binaries[0]['sha256'] == runtime['binary']['sha256']
        output['observed_binary_matches_official_member'] = matched
        output['status'] = 'FIXED_RELEASE_BINARY_MATCH' if matched else 'FIXED_RELEASE_BINARY_NO_MATCH'
        output['limits'] = {'release_archives':1,'compressed_bytes':32*1024*1024,
                            'expanded_bytes':128*1024*1024,'members':64,'member_bytes':64*1024*1024}
    except Exception as exc:
        output.update(status='PUBLIC_COMPARISON_INCOMPLETE',stage=stage,
                      error_type=type(exc).__name__ if type(exc).__name__ in
                      {'ValueError','HTTPError','URLError','TimeoutError','KeyError'} else 'Exception',
                      raw_error_withheld=True)
    output['compared_at_utc'] = datetime.now(timezone.utc).isoformat()
    output['script_sha256'] = sha(Path(__file__).read_bytes())
    (HERE/'official_provenance_comparison.json').write_text(json.dumps(output,indent=2)+'\n')
    print(json.dumps(output,indent=2))


if __name__ == '__main__':
    main()
