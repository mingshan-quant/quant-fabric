"""Compose a successor from the unchanged preimage, never the frozen old candidate."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2] / 'worker-v106/runtime-investigation/route/base/hub_main.py'
BASE_SHA = 'c008e1a0534f6854492c6adc750518e87fc6d774123459d1eaef49109d874b52'
HOOK = '''    retry_target = (target_worker_version, target_package_hash, target_source_hash,
                    target_manifest_identity_hash)
    retry_delay = worker_update_retry_delay(node_id, retry_target, states)
    if retry_delay:
        record_worker_update_retry_delay(node_id, retry_target, retry_delay)
        if retry_delay['defer']:
            return ''
'''


def compose():
    source = BASE.read_text()
    assert hashlib.sha256(source.encode()).hexdigest() == BASE_SHA
    helper = (HERE / 'retry_delay.py').read_text()
    defs = '\n\n'.join(ast.get_source_segment(helper, n) for n in ast.parse(helper).body if isinstance(n, ast.FunctionDef))
    marker = 'def ensure_worker_upgrade_task(node_id: str, reason: str):'
    insert = '    task_id = next_task_id(f"worker-self-update-{node_id}-001", states)'
    assert source.count(marker) == source.count(insert) == 1
    composed = source.replace(marker, defs + '\n\n\n' + marker, 1).replace(insert, HOOK + insert, 1)
    compile(composed, 'candidate_main.py', 'exec')
    return source, composed


if __name__ == '__main__':
    source, composed = compose()
    (HERE / 'candidate_main.py').write_text(composed)
    (HERE / 'main.patch').write_text(''.join(difflib.unified_diff(source.splitlines(True), composed.splitlines(True), fromfile='a/main.py', tofile='b/main.py')))
    pins = {'status': 'STAGED_ONLY', 'preimage_main_sha256': BASE_SHA, 'files': {
        n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('retry_delay.py', 'candidate_main.py', 'main.patch', 'build.py')}}
    (HERE / 'BUILD.json').write_text(json.dumps(pins, indent=2) + '\n')
    print(json.dumps(pins))
