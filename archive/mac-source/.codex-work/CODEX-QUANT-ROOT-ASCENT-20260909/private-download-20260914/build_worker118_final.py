"""Three-member diagnostic successor; economic engine and frozen inputs unchanged."""
import ast
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile
from context import B

P = B / 'publication118-final'
PREV = B.parent / 'live-preflight-20260913/publication117'
BASE = PREV / 'worker-v117'
NAME = 'local-worker-client_windows_v1'

def sha(raw): return hashlib.sha256(raw).hexdigest()
def enc(x): return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
def freeze(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw, str(path)
    else:
        with path.open('xb') as f: f.write(raw)

class VersionOverlay(ast.NodeTransformer):
    def visit_Constant(self, node):
        if type(node.value) is int and node.value in (116, 117):
            node.value += 1
        elif isinstance(node.value, str) and not re.fullmatch('[0-9a-f]{64}', node.value):
            node.value = re.sub('116|117', lambda m: str(int(m.group()) + 1), node.value)
        return node

    def visit_alias(self, node):
        if node.name == 'publish_worker_v117': node.name = 'publish_worker_v118'
        return node

def adapters(old, new, receipt_sha):
    source = PREV / 'publish_worker_v117.py'
    tree = VersionOverlay().visit(ast.parse(source.read_bytes()))
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            if n.targets[0].id == 'PINS': n.value = ast.parse(repr({117: old, 118: new}), mode='eval').body
            elif n.targets[0].id == 'RECEIPT_SHA': n.value = ast.Constant(receipt_sha)
    class Members(ast.NodeTransformer):
        def visit_Call(self, n):
            self.generic_visit(n)
            if isinstance(n.func, ast.Name) and n.func.id == 'require' and len(n.args) == 2 and isinstance(n.args[1], ast.Constant) and n.args[1].value == 'unexpected_member_change':
                return ast.parse('require(set(current.members) == set(new.members) and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT,"qf_paired_worker.py","qf_research_artifact_transport.py"}, "unexpected_member_change")').body[0].value
            return n
    tree = Members().visit(tree); ast.fix_missing_locations(tree)
    freeze(P / 'publish_worker_v118.py', (ast.unparse(tree) + '\n').encode())
    test = VersionOverlay().visit(ast.parse((PREV / 'test_publication117.py').read_bytes()))
    for n in test.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == 'BASE':
            n.value = ast.parse('HERE.parents[1] / "live-preflight-20260913/publication117/worker-v117"', mode='eval').body
    class GatePath(ast.NodeTransformer):
        def visit_Constant(self, node):
            if node.value == 'preimage/10_scripts/worker_dispatch_gate.py':
                node.value = 'source/10_scripts/worker_dispatch_gate.py'
            return node
    test = GatePath().visit(test); ast.fix_missing_locations(test)
    freeze(P / 'test_publication118.py', (ast.unparse(test) + '\n').encode())
    return {'publisher_parent_sha256': sha(source.read_bytes()),
            'mechanical_delta': '117 to 118 pins; three changed members; fresh retained native gate fixture'}

def main():
    delivery = json.loads((B / 'worker-sidecar/r2/DELIVERY.json').read_bytes())
    for row in delivery['candidate_files']:
        assert sha(Path(row['path']).read_bytes()) == row['sha256'], 'sub-builder candidate changed'
    archive = (BASE / (NAME + '_v117.zip')).read_bytes()
    mr = (BASE / (NAME + '_v117_manifest.json')).read_bytes()
    manifest = json.loads(mr)
    old = {'archive': sha(archive), 'manifest': sha(mr), 'source': manifest['source_hash']}
    assert old == {'archive': '75210166dda450335ede274cde83b9fc8644bd57d7a1f56078a12f29c14f2e73',
                   'manifest': 'aaf5d1e941f24b8a3f7c33515b439893b46220482e359c23a612034de46ff9a9',
                   'source': 'e485489f91b350e9c3b77ebb81dce8c558c2b6effbfae77ac94e5c9990286eb7'}
    with zipfile.ZipFile(io.BytesIO(archive)) as z: members = {n: z.read(n) for n in z.namelist()}
    assert len(members) == 26
    target = dict(members)
    for name in ('qf_paired_worker.py', 'qf_research_artifact_transport.py'):
        target[name] = (B / 'worker-sidecar/r2/candidate' / name).read_bytes()
    paired = target['qf_paired_worker.py']
    assert paired.count(b'PREFLIGHT_VERSION = "1.1.23.117"') == 1
    target['qf_paired_worker.py'] = paired.replace(
        b'PREFLIGHT_VERSION = "1.1.23.117"', b'PREFLIGHT_VERSION = "1.1.23.118"', 1).replace(
        b'"preflight_requires_117"', b'"preflight_requires_118"')
    client = target['local_worker_client.py']
    assert client.count(b'VERSION = "1.1.23.117"') == 1
    assert client.count(b'normalize_worker_version(VERSION) == "1.1.23.117"') == 1
    target['local_worker_client.py'] = client.replace(
        b'VERSION = "1.1.23.117"', b'VERSION = "1.1.23.118"', 1).replace(
        b'normalize_worker_version(VERSION) == "1.1.23.117"',
        b'normalize_worker_version(VERSION) == "1.1.23.118"', 1)
    changed = {n for n in members if members[n] != target[n]}
    assert changed == {'local_worker_client.py', 'qf_paired_worker.py', 'qf_research_artifact_transport.py'}
    assert sha(target['qf_paired_calibration.py']) == '0eb8096a9294799efe720b1502db8a68d601b553aa1ba8ced7081c326e1c8a05'
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for name, raw in sorted(target.items()):
            if name.endswith('.py'): compile(raw, name, 'exec')
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 14, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED; info.external_attr = 0o100644 << 16
            z.writestr(info, raw); freeze(P / 'worker-v118' / name, raw)
    package = out.getvalue(); stamp = P / 'build-time.json'
    if not stamp.exists(): freeze(stamp, enc({'at': datetime.now(timezone.utc).isoformat()}))
    now = json.loads(stamp.read_bytes())['at']
    manifest.update(worker_version='V1.1.23.118', current_worker_version='V1.1.23.118', manifest_id=NAME+'_V1.1.23.118',
        generated_at=now, updated_at=now, source_hash=sha(target['local_worker_client.py']),
        package_hash=sha(package), zip_sha256=sha(package), package_size_bytes=len(package),
        files=[{'path': n, 'sha256': sha(raw)} for n, raw in sorted(target.items())],
        based_on_local_release={'version': '1.1.23.117', **old},
        rollback={'scope': 'retained117 native updater; no direct Windows mutation', **old})
    manifest['paired_live_preflight_patch']['module_sha256'] = sha(target['qf_paired_worker.py'])
    manifest['paired_private_transport_patch'] = {'schema': 'qf_paired_transport_diagnostic_v1',
        'module_sha256': sha(target['qf_research_artifact_transport.py']), 'timeout_increased': False,
        'economic_retry_policy_changed': False, 'engine_unchanged': True, 'independent_acceptance': False}
    mr = enc(manifest) + b'\n'
    receipt = {'source_sha256': manifest['source_hash'], 'package_sha256': sha(package), 'manifest_sha256': sha(mr),
        'manifest_identity_sha256': sha(enc(manifest)), 'package_members': 26, 'independent_acceptance': False}
    rr = enc(receipt) + b'\n'; new = {'archive': sha(package), 'manifest': sha(mr), 'source': manifest['source_hash']}
    for name, raw in [(NAME+'_v118.zip', package), (NAME+'_v118_manifest.json', mr), ('CAS_RECEIPT.json', rr)]:
        freeze(P / 'worker-v118' / name, raw)
    result = {'base': old, 'target': new, 'receipt_sha256': sha(rr), 'changed_members': sorted(changed),
              'added_members': [], 'published': False, 'adapters': adapters(old, new, sha(rr))}
    result['integration_delta'] = 'Worker version, preflight receiver version and capability advertisement117->118; Hub minimum>=117 retained; research/economic engine unchanged'
    freeze(P / 'build-receipt.json', enc(result) + b'\n')
    print(json.dumps(result))

if __name__ == '__main__': main()
