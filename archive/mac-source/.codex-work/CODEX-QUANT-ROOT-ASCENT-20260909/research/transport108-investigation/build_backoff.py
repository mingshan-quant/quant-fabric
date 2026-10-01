"""Compose only this owned candidate; never patch a shared or remote file."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent / "worker-v106/runtime-investigation/route/base/hub_main.py"
BASE_SHA = "c008e1a0534f6854492c6adc750518e87fc6d774123459d1eaef49109d874b52"
HOOK = '''    cooldown = self_update_transport_backoff(
        node_id,
        (target_worker_version, target_package_hash, target_source_hash,
         target_manifest_identity_hash),
        states, _transport_latest_index, EVIDENCE_INBOX,
    )
    if cooldown:
        generation_id = 'self-update-transport-cooldown-' + hashlib.sha256(
            json.dumps(cooldown, sort_keys=True).encode('utf-8')
        ).hexdigest()[:24]
        if not any(row.get('generation_id') == generation_id for row in
                   read_jsonl_tail(TASK_GENERATION_LEDGER, max_lines=2000, max_bytes=1048576)):
            append_task_generation({
                'event': 'task_generation_skipped', 'generation_id': generation_id,
                'target_node': node_id, 'task_type': 'worker_self_update',
                'created_task_id': '', 'skip_reason': cooldown['reason'], **cooldown,
            })
        return ''
'''


if __name__ == '__main__':
    raw = BASE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == BASE_SHA
    source = raw.decode()
    helper = (HERE / 'backoff_candidate.py').read_text()
    defs = [ast.get_source_segment(helper,n) for n in ast.parse(helper).body if isinstance(n,ast.FunctionDef)]
    marker = 'def ensure_worker_upgrade_task(node_id: str, reason: str):'
    insert = '    task_id = next_task_id(f"worker-self-update-{node_id}-001", states)'
    assert source.count(marker) == source.count(insert) == 1
    candidate = source.replace('import os\n', 'import os\nimport stat\nimport sqlite3\n', 1)
    candidate = candidate.replace(marker, '\n\n'.join(defs)+'\n\n\n'+marker, 1)
    candidate = candidate.replace(insert, HOOK+insert, 1)
    compile(candidate, 'candidate_main.py', 'exec')
    (HERE/'candidate_main.py').write_text(candidate)
    patch = ''.join(difflib.unified_diff(source.splitlines(True), candidate.splitlines(True),
                                       fromfile='a/main.py', tofile='b/main.py'))
    (HERE/'backoff_hook.patch').write_text(patch)
    pins = {'status':'STAGED_ONLY','preimage_main_sha256':BASE_SHA,
            'files':{n:hashlib.sha256((HERE/n).read_bytes()).hexdigest() for n in
                     ('backoff_candidate.py','candidate_main.py','backoff_hook.patch','build_backoff.py')}}
    (HERE/'BACKOFF_BUILD.json').write_text(json.dumps(pins,indent=2)+'\n')
    print(json.dumps(pins))
