"""One-file staged API guard; requires exact deployed terminal-delay preimage."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/'transport108-investigation/successor-terminal-delay/candidate_main.py'
BASE_SHA='ee31e46c8af33d40897c57b0c15ffb640fc6c71971f22f88c5ee4ed74bbbd780'
LOADER_OLD='''        data = json.loads(LATEST_NODE_STATE.read_text(encoding="utf-8"))'''
LOADER_NEW='''        if max_bytes:
            with LATEST_NODE_STATE.open("rb") as handle:
                raw = handle.read(max_bytes + 1)
            if len(raw) > max_bytes:
                return {}
            data = json.loads(raw)
        else:
            data = json.loads(LATEST_NODE_STATE.read_text(encoding="utf-8"))'''
LOOP='''        pin_blockers = task_declared_runtime_pin_blockers(task, body.node_id, body.worker_generation)
        if pin_blockers:
            blocked_candidate_gates.append({
                'task_id': task_id, 'task_type': task_type,
                'decision': 'DENY', 'blockers': pin_blockers,
            })
            continue
'''
ATOMIC='''        pin_blockers = task_declared_runtime_pin_blockers(current, node_id, worker_generation)
        if pin_blockers:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            return {'status': 'no_task', 'message': 'task_declared_runtime_pin_blocked',
                    'task_id': task_id, 'blockers': pin_blockers}
'''
RESULT='''        if claim.get('status') == 'no_task':
            blocked_candidate_gates.append({
                'task_id': task_id, 'task_type': task_type,
                'decision': 'DENY', 'blockers': claim.get('blockers') or [],
            })
            continue
'''


def compose():
    base=BASE.read_text(); assert hashlib.sha256(base.encode()).hexdigest()==BASE_SHA
    helper=(HERE/'runtime_pin.py').read_text()
    defs='\n\n'.join(ast.get_source_segment(helper,n) for n in ast.parse(helper).body if isinstance(n,ast.FunctionDef))
    marker='def claim_task_atomically(task_id: str, node_id: str, worker_generation: str) -> dict:'
    loop='        bootstrap_task = bootstrap_pointer_task_allowed(task, body.node_id)'
    atomic='        v8_submit_command(\n            f"task_claim:{task_id}:{claim_id}",'
    result='        running = claim["task"]'
    for text in (marker,loop,atomic,result):assert base.count(text)==1
    candidate=base.replace(marker,defs+'\n\n\n'+marker,1).replace(loop,LOOP+loop,1).replace(atomic,ATOMIC+atomic,1).replace(result,RESULT+result,1)
    assert candidate.count(LOADER_OLD)==1
    candidate=candidate.replace('def load_latest_node_state_file() -> dict[str, dict]:',
        'def load_latest_node_state_file(max_bytes: int = 0) -> dict[str, dict]:',1).replace(LOADER_OLD,LOADER_NEW,1)
    compile(candidate,'candidate_main.py','exec')
    return base,candidate


if __name__=='__main__':
    base,candidate=compose()
    (HERE/'preimage_main.py').write_text(base)
    (HERE/'candidate_main.py').write_text(candidate)
    (HERE/'main.patch').write_text(''.join(difflib.unified_diff(base.splitlines(True),candidate.splitlines(True),fromfile='a/main.py',tofile='b/main.py')))
    data={'status':'STAGED_ONLY','preimage_main_sha256':BASE_SHA,'files':{n:hashlib.sha256((HERE/n).read_bytes()).hexdigest() for n in ('runtime_pin.py','candidate_main.py','main.patch','preimage_main.py','build.py')}}
    (HERE/'BUILD.json').write_text(json.dumps(data,indent=2)+'\n'); print(json.dumps(data))
