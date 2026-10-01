"""Mechanically bind the existing tested publication transaction to 108 -> 109."""
import ast
import hashlib
import json
from pathlib import Path

D = Path(__file__).resolve().parents[1]
OLD = D/'research/worker-v108-publication'
NEW = D/'research/worker-v109-publication'
STAGE = D/'worker-v109'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def emit(path, raw):
    if path.exists():
        assert path.read_bytes() == raw, 'immutable_build_output_changed'
        return
    path.write_bytes(raw)


def main():
    source = (OLD/'publish_worker_v108.py').read_bytes()
    tests = (OLD/'test_publication.py').read_bytes()
    assert sha(source) == '867f78bdb186bdcaf0cf173f8b805e8d482c15456156e6293bf7b34d39974794'
    assert sha(tests) == '6dc8e13dd7293f97de68bf7e2303bbf6aae67d3f2607fedeef910da0ac7928ac'
    receipt_raw = (STAGE/'CAS_RECEIPT.json').read_bytes()
    receipt = json.loads(receipt_raw)
    old_manifest = (D/'worker-v108/local-worker-client_windows_v1_v108_manifest.json').read_bytes()
    before = json.loads(old_manifest)
    pins = {108: {'source':before['source_hash'], 'archive':before['package_hash'], 'manifest':sha(old_manifest)},
            109: {'source':receipt['source_sha256'], 'archive':receipt['package_sha256'], 'manifest':receipt['manifest_sha256']}}
    transformed = source.decode().replace('108', '109').replace('106', '108')
    tree = ast.parse(transformed)
    lines = transformed.splitlines(keepends=True)
    for node in reversed(tree.body):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in {'PINS','RECEIPT_SHA'}:
                value = pins if name == 'PINS' else sha(receipt_raw)
                lines[node.lineno-1:node.end_lineno] = [name+' = '+repr(value)+'\n']
    result = ''.join(lines)
    assert result.count('set(current.members) < set(new.members)') == 1
    result = result.replace('set(current.members) < set(new.members)', 'set(current.members) == set(new.members)')
    new_tests = tests.decode().replace('108','109').replace('106','108')
    assert new_tests.count('len(claim["preimage"]), 22') == 1
    new_tests = new_tests.replace('len(claim["preimage"]), 22', 'len(claim["preimage"]), 24')
    new_tests = new_tests.replace('D / "research/publish_worker_v108.py"',
                                'D / "research/worker-v108-publication/publish_worker_v108.py"')
    compile(result, 'publish_worker_v109.py', 'exec')
    compile(new_tests, 'test_publication.py', 'exec')
    NEW.mkdir(exist_ok=True)
    emit(NEW/'publish_worker_v109.py', result.encode())
    emit(NEW/'test_publication.py', new_tests.encode())
    manifest = {'kind':'existing_transaction_version_rebind', 'base_source_sha256':sha(source),
        'base_tests_sha256':sha(tests), 'candidate_receipt_sha256':sha(receipt_raw),
        'pins':pins, 'changed_transaction_semantics':'equal 22-member inventory, no added or removed members',
        'publisher_sha256':sha(result.encode()), 'tests_sha256':sha(new_tests.encode()),
        'published':False,'formal_acceptance':False}
    emit(NEW/'ADAPTER_MANIFEST.json', (json.dumps(manifest,indent=2)+'\n').encode())
    print(json.dumps(manifest))


if __name__ == '__main__':
    main()
