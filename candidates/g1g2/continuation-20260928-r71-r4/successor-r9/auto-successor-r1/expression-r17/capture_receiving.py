"""Preserve this turn's actual source and observed context, never infer UI speed."""
import hashlib
import json
from pathlib import Path

SESSION=Path('/Users/dengmingshan/.codex/sessions/2026/05/20/rollout-2026-05-20T00-09-26-019e40ff-ce83-7791-9a83-5768cfa08586.jsonl')
def main():
    context=None; source=None
    with SESSION.open() as stream:
        for line in stream:
            value=json.loads(line); payload=value.get('payload') or {}
            if value.get('type')=='turn_context':
                context={'record_at':value.get('timestamp'),
                    'actual_fields':{k:payload.get(k) for k in ('model','effort','reasoning_effort','service_tier')},
                    'speed':'NOT_VERIFIED_FROM_CONTEXT'}
            if value.get('type')=='response_item' and payload.get('role')=='user':
                texts=[x.get('text','') for x in payload.get('content',[]) if isinstance(x,dict)]
                text='\n'.join(texts)
                if '先核增量与在途' in text and '1vfpoUGb' in text:
                    source=text
    if not source or not context:
        raise RuntimeError('this_turn_source_or_context_not_found')
    target=Path(__file__).resolve().parent/'evidence'; target.mkdir(exist_ok=True)
    source_path=target/'RECEIVED.txt'; source_path.write_text(source+'\n')
    value={'session_id':'019e40ff-ce83-7791-9a83-5768cfa08586','source_sha256':hashlib.sha256(source_path.read_bytes()).hexdigest(),
        'context':context,'request_is_not_switch_proof':True}
    (target/'actual-model-receiving.json').write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(value,ensure_ascii=False))

if __name__=='__main__': main()
