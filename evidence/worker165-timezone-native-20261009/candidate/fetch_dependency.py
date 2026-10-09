"""Fetch one fixed public tzdata wheel, never install or execute it."""
import base64
import csv
import hashlib
import io
import json
from pathlib import Path
import ssl
import urllib.request
import zipfile

BASE = Path(__file__).resolve().parent
VERSION = '2026.4'
WHEEL = 'tzdata-2026.4-py2.py3-none-any.whl'
WHEEL_SHA = 'c2169a8b0a7a5e9674da5a135ccdfb2b3e671b333ed9fed17b41f73c34476e81'
URL = 'https://files.pythonhosted.org/packages/f9/bc/8737e8d54cf51106118039b83f485a4783112fab49ea9d044b234978a46e/' + WHEEL
META = 'https://pypi.org/pypi/tzdata/2026.4/json'


def save(name, raw):
    path = BASE/name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def get(url):
    context = ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(certifi.where())
    except ImportError:
        pass
    with urllib.request.urlopen(url, context=context, timeout=20) as response:
        assert response.status == 200 and response.url == url
        raw = response.read(512*1024+1)
        assert len(raw) <= 512*1024
        return raw


def main():
    metadata = get(META)
    save('sources/pypi-tzdata-2026.4.json', metadata)
    value = json.loads(metadata)
    record = next(row for row in value['urls'] if row['filename'] == WHEEL)
    assert record['digests']['sha256'] == WHEEL_SHA and record['url'] == URL and record['size'] == 347494
    raw = get(URL)
    assert len(raw) == 347494 and hashlib.sha256(raw).hexdigest() == WHEEL_SHA
    save('sources/'+WHEEL, raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        records = list(csv.reader(io.StringIO(archive.read('tzdata-2026.4.dist-info/RECORD').decode())))
        verified = 0
        for name, digest, size in records:
            if not digest:
                continue
            data = archive.read(name)
            assert len(data) == int(size)
            assert digest == 'sha256='+base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()
            verified += 1
        names = [name for name in archive.namelist() if 'LICENSE' in name]
        licenses = []
        for name in names:
            data = archive.read(name)
            save('sources/'+name.replace('/', '__'), data)
            licenses.append({'member': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        data = archive.read('tzdata/zoneinfo/Asia/Shanghai')
        assert hashlib.sha256(data).hexdigest() == 'bf8b7ed82fe6e63e6d98f8cea934eeac901cd16aba85eb5755ce3f8b4289ea8a'
        local = Path('/Users/dengmingshan/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/site-packages/tzdata/zoneinfo/Asia/Shanghai')
        receipt = {'version': VERSION, 'IANA_version': '2026d', 'metadata_url': META,
            'wheel_url': URL, 'wheel_sha256': WHEEL_SHA, 'wheel_bytes': len(raw),
            'license': value['info']['license'], 'license_members': licenses,
            'RECORD_members_verified': verified, 'Shanghai_bytes': len(data),
            'Shanghai_sha256': hashlib.sha256(data).hexdigest(),
            'matches_existing_bundled_runtime_data': local.read_bytes() == data,
            'publisher_signature_verified': False, 'installed_or_executed': False}
    save('DEPENDENCY_SOURCE.json', (json.dumps(receipt, indent=2)+'\n').encode())
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
