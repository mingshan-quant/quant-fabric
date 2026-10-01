"""One reviewed same-member successor, using the existing pinned publisher."""
import ast
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import zipfile
from context import B

P = B / 'publication115'
NAME = 'local-worker-client_windows_v1'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def enc(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def freeze(p, raw):
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        assert p.read_bytes() == raw, str(p)
    else:
        with p.open('xb') as f:
            f.write(raw)


def main():
    base = B / 'publication114/worker-v114'
    old_archive = (base / (NAME + '_v114.zip')).read_bytes()
    old_manifest = (base / (NAME + '_v114_manifest.json')).read_bytes()
    pins = {114: {'archive': '2f53840ac08527494575af6c73b9be879bf7b96e4afb70673b2a258f422a49fe',
                  'manifest': '3a3265f59255b92b6c7d5e8fd2bd0e1c06a3bba80ccc7c02d5edf5bc9f933a1e',
                  'source': 'cfa86b2acae21001019e45d935ae406007aff8073f9a7977001a4efc346b4700'}}
    assert sha(old_archive) == pins[114]['archive'] and sha(old_manifest) == pins[114]['manifest']
    with zipfile.ZipFile(io.BytesIO(old_archive)) as z:
        old = {name: z.read(name) for name in z.namelist()}
    assert all(Path(n).name == n for n in old) and len(old) == 24
    target = dict(old)
    text = old['local_worker_client.py'].decode()
    assert text.count('VERSION = "1.1.23.114"') == 1
    target['local_worker_client.py'] = text.replace('VERSION = "1.1.23.114"', 'VERSION = "1.1.23.115"').encode()
    reviewed = json.loads((B / 'reviewed115-inputs.json').read_bytes())
    assert set(reviewed) == {'deepseek_harness_canary.py', 'qf_paired_worker.py', 'qf_research_artifact_transport.py'}
    for name, row in reviewed.items():
        raw = (B / row['path']).read_bytes()
        assert sha(raw) == row['sha256'], name
        target[name] = raw
    changed = {k for k in target if target[k] != old[k]}
    assert changed == {'local_worker_client.py', *reviewed}
    for name, raw in old.items():
        freeze(P / 'worker-v114' / name, raw)
    freeze(P / 'worker-v114' / (NAME + '_v114.zip'), old_archive)
    freeze(P / 'worker-v114' / (NAME + '_v114_manifest.json'), old_manifest)
    for name, raw in target.items():
        if name.endswith('.py'):
            compile(raw, name, 'exec')
        freeze(P / 'worker-v115' / name, raw)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for name, raw in sorted(target.items()):
            item = zipfile.ZipInfo(name, date_time=(2026, 9, 13, 0, 0, 0))
            item.compress_type, item.external_attr = zipfile.ZIP_DEFLATED, 0o100644 << 16
            z.writestr(item, raw)
    package = out.getvalue()
    stamp = P / 'build-time.json'
    if not stamp.exists():
        freeze(stamp, enc({'generated_at': datetime.now(timezone.utc).isoformat()}))
    now = json.loads(stamp.read_bytes())['generated_at']
    manifest = json.loads(old_manifest)
    for key in ('worker_version', 'current_worker_version'):
        manifest[key] = 'V1.1.23.115'
    manifest.update(manifest_id=NAME + '_V1.1.23.115', generated_at=now, updated_at=now,
                    source_hash=sha(target['local_worker_client.py']), package_hash=sha(package),
                    zip_sha256=sha(package), package_size_bytes=len(package),
                    files=[{'path': n, 'sha256': sha(r)} for n, r in sorted(target.items())],
                    based_on_local_release={'version': '1.1.23.114', **pins[114]},
                    rollback={'scope': 'retained114 formal updater; no direct Windows mutation', **pins[114]})
    raw_manifest = enc(manifest) + b'\n'
    pins[115] = {'archive': sha(package), 'manifest': sha(raw_manifest), 'source': manifest['source_hash']}
    receipt = {'source_sha256': manifest['source_hash'], 'package_sha256': sha(package),
               'manifest_sha256': sha(raw_manifest), 'manifest_identity_sha256': sha(enc(manifest)),
               'package_members': 24, 'independent_acceptance': False}
    raw_receipt = enc(receipt) + b'\n'
    freeze(P / 'worker-v115' / (NAME + '_v115.zip'), package)
    freeze(P / 'worker-v115' / (NAME + '_v115_manifest.json'), raw_manifest)
    freeze(P / 'worker-v115/CAS_RECEIPT.json', raw_receipt)
    previous = B.parent / 'continuation-20260913/publication113'
    source = (previous / 'publish_worker_v113.py').read_text().replace('113', '115').replace('112', '114')
    source = source.replace('== 22, "receipt_member_count"', '== 24, "receipt_member_count"')
    tree, lines = ast.parse(source), source.splitlines(keepends=True)
    for node in reversed(tree.body):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            key = node.targets[0].id
            if key in ('PINS', 'RECEIPT_SHA'):
                lines[node.lineno - 1:node.end_lineno] = [key + ' = ' + repr(pins if key == 'PINS' else sha(raw_receipt)) + '\n']
    publisher = ''.join(lines).encode()
    freeze(P / 'publish_worker_v115.py', publisher)
    tests = (previous / 'test_publication113.py').read_text().replace('113', '115').replace('112', '114')
    tests = tests.replace('result["members"], 22)', 'result["members"], 24)')
    tests = tests.replace('len(claim["preimage"]), 24)', 'len(claim["preimage"]), len(self.old.members) + 2)')
    tests = tests.split('if __name__ == "__main__":', 1)[0]
    freeze(P / 'test_publication115.py', tests.encode())
    freeze(P / 'build-receipt.json', enc({'base': pins[114], 'target': pins[115],
                                        'publisher_sha256': sha(publisher), 'changed_members': sorted(changed),
                                        'published': False}) + b'\n')
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
