"""Local, digest-checked fixture extraction; no network and no target execution.

Only parsed captures are available locally for some originals. Serialize with
known producer JSON formats and retain ONLY bytes matching the captured SHA.
This is hash-matched byte reconstruction, not a fresh read of Hub storage.
"""
import importlib.util
import json
from pathlib import Path
from repair2 import sha, ORIGINAL_SHA, OLD_SHA, FAILED_SHA, REQUEST_SHA, DECISION_SHA

B = Path(__file__).resolve().parent
C = B.parent


def matching(value, expected):
    for ascii in (True, False):
        for sort in (True, False):
            for indent in (2, 4, None):
                for newline in ('\n', ''):
                    raw = (json.dumps(value, ensure_ascii=ascii, sort_keys=sort,
                                      indent=indent, allow_nan=False) + newline).encode()
                    for encoded in (raw, raw.replace(b'\n', b'\r\n')):
                        if sha(encoded) == expected:
                            return encoded
    raise ValueError('Cannot reconstruct captured exact bytes: ' + expected)


def main():
    names = ['supply-inputs/policy.json', 'same-allocation-repair1-v128.json',
             'repair1-final-settlement-observation.json', 'repair_allocation128.py',
             'chain-evidence/20260919T232007826471Z.json']
    sources = {name: (C/name).read_bytes() for name in names}
    receipt = json.loads(sources[names[1]])
    settlement = json.loads(sources[names[2]])
    chain = json.loads(sources[names[4]])
    original = json.loads(sources[names[0]])
    assert sha(sources[names[0]]) == ORIGINAL_SHA
    spec = importlib.util.spec_from_file_location('frozen128', C/'repair_allocation128.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    first, second = chain['rounds']
    old = mod.successor(original, [{'sequence': 1, 'request': first['request'],
        'request_reference': first['request_reference'],
        'decision': first['decision.json']['value']}], mod.WORKER, receipt['preflight'])
    failed = next(r['value'] for r in chain['evidence'] if r['reference']['sha256'] == FAILED_SHA)
    task_id = second['request']['task']['task_id']
    hist = {k: [r['payload'] for r in chain['canonical_rows'][k]
                if r['payload'].get('task_id') == task_id]
            for k in ('tasks', 'results', 'evidence_index')}
    outputs = {
        'original.json': sources[names[0]], 'predecessor.json': matching(old, OLD_SHA),
        'repair1-receipt.json': sources[names[1]], 'settlement.json': sources[names[2]],
        'failure.json': matching(failed, FAILED_SHA),
        'request.json': matching(second['request'], REQUEST_SHA),
        'decision.json': matching(settlement['decisions'][0]['value'], DECISION_SHA),
        'failure-history.json': (json.dumps(hist, sort_keys=True, indent=2) + '\n').encode(),
    }
    out = B/'fixtures'
    out.mkdir(exist_ok=True)
    for name, raw in outputs.items():
        path = out/name
        if path.exists():
            if path.read_bytes() != raw:
                raise ValueError('Existing fixture mismatch: ' + name)
        else:
            path.write_bytes(raw)
    custody = {'status': 'LOCAL_CAPTURE_EXTRACTION_NOT_FRESH_HUB_READ',
        'sources': [{'path': k, 'sha256': sha(v)} for k, v in sources.items()],
        'files': [{'path': k, 'sha256': sha(v), 'bytes': len(v)} for k, v in outputs.items()],
        'method': 'Exact producer SHA matches required for reconstructed policy/request/decision/raw failure; canonical history is filtered parsed capture, not raw DB bytes',
        'worker129_preflight': 'NOT_SUPPLIED_NOT_CLAIMED'}
    raw = (json.dumps(custody, sort_keys=True, indent=2) + '\n').encode()
    path = out/'CUSTODY.json'
    if path.exists() and path.read_bytes() != raw:
        raise ValueError('Existing custody mismatch')
    path.write_bytes(raw)
    print(json.dumps(custody))


if __name__ == '__main__':
    main()
