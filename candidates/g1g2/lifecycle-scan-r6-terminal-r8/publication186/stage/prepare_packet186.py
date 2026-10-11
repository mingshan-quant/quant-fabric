"""Offline packet preparation only; original186 bytes, no transport or authority."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat

HERE = Path(__file__).resolve().parent
RELEASE = Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/windows-adoption/host177-handoff/release186-terminal-absence-r8-r1")
INVENTORY_SHA = '650a3daf09551498ce7e13546078322e0d6d4c8616a681cc09c15c93d40203e1'
REQUIREMENTS_SHA = 'a1c1bb65f8f9c7255469fdc75ad1714d68d3faa38a7c8552aaaca6521fc6a9cc'
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def need(ok, code):
    if not ok:
        raise ValueError(code)


def read(path, limit):
    need(path.is_absolute() and '..' not in path.parts, 'absolute_no_dotdot')
    for p in reversed(path.parents):
        need(stat.S_ISDIR(p.lstat().st_mode), 'plain_parent')
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit,
         'plain_bounded_file')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
    need(len(raw) == before.st_size and key(before) == key(opened) == key(after) == key(path.lstat()),
         'source_changed')
    return raw


def row(name, raw):
    return dict(name=name, sha256=sha(raw), base64=base64.b64encode(raw).decode('ascii'))


def runtime_rows():
    raw = read(HERE / 'INVENTORY.json', 65536)
    need(sha(raw) == INVENTORY_SHA, 'fixed_inventory')
    rows = []
    for item in json.loads(raw)['files']:
        content = read(Path(item['source']), 4*1024*1024)
        need(len(content) == item['bytes'] and sha(content) == item['sha256'], 'runtime_source_pin')
        rows.append(row(item['path'], content))
    return rows


def review_rows(path, expected):
    need(type(expected) is str and re.fullmatch('[0-9a-f]{64}', expected), 'actual_review_sha')
    raw = read(path, 1024*1024)
    need(sha(raw) == expected, 'actual_review_pin')
    value = json.loads(raw)
    req = read(RELEASE / 'PUBLICATION_REVIEW_REQUIREMENTS.json', 65536)
    need(sha(req) == REQUIREMENTS_SHA, 'frozen_requirements')
    for key, wanted in json.loads(req)['exact_fields'].items():
        need(type(value.get(key)) is type(wanted) and value[key] == wanted, 'review_binding:' + key)
    support = {"schema":"worker186_original_bounded_publication_supervisor_v1","script_sha256":"1dbc3abdc0e79069309a5bf2e67f7ce827d9302db2467ac216502e3fe787f31b","publication_subset_manifest_sha256":"115ab808ae6040b3c36ecf9ae41dc20ef9f832a04884a20ac5f864b92cfd8602","publisher_sha256":"166d5abdd6c1fd84cf9a2d722f133350f8b964ce901ed0f806370e722f163732","stream_limit_bytes":2097152,"main_deadline_seconds":180,"normal_wait_seconds":2,"owned_reap_grace_seconds":5,"automatic_retry":False,"stderr_raw_exported":False,"Main_only_execution":True}
    need(value.get('orchestration_support') == support
         and all(type(value['orchestration_support'][k]) is type(v) for k, v in support.items()),
         'original_supervisor_review_extension')
    return [row('review/results.json', raw)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('runtime')
    rev = sub.add_parser('review')
    rev.add_argument('--review', type=Path, required=True)
    rev.add_argument('--review-sha256', required=True)
    args = parser.parse_args()
    rows = runtime_rows() if args.mode == 'runtime' else review_rows(args.review, args.review_sha256)
    raw = (json.dumps(rows, sort_keys=True, separators=(',', ':')) + '\n').encode()
    need(len(raw) <= 8*1024*1024, 'packet_bound')
    target = HERE / ('RUNTIME_PACKET.json' if args.mode == 'runtime' else 'REVIEW_PACKET.json')
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps(dict(path=str(target), bytes=len(raw), sha256=sha(raw), files=len(rows),
                         offline_only=True, review_generated=False, authority_granted=False)))


if __name__ == '__main__':
    main()
