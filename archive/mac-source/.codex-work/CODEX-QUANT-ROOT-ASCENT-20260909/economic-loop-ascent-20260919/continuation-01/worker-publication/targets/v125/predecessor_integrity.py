"""Read-only predecessor inventory; all receipts are local to target125."""
import hashlib
import json
from pathlib import Path
import sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'v124'


def snapshot():
    return {str(p.relative_to(OLD)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(OLD.rglob('*')) if p.is_file() and not any(x.startswith('.') or x=='__pycache__' for x in p.relative_to(OLD).parts)}


if __name__=='__main__':
    baseline=HERE/'predecessor-integrity.before.json'
    if '--record' in sys.argv:
        with baseline.open('x') as stream:json.dump(snapshot(),stream,indent=2,sort_keys=True)
        print('PREDECESSOR_SNAPSHOT_RECORDED')
    else:
        previous=json.loads(baseline.read_bytes());current=snapshot()
        changed=[n for n,h in previous.items() if current.get(n)!=h]
        result={'predecessor':'v124','verified_files':len(previous),'changed_or_missing':changed,
                'new_files':sorted(set(current)-set(previous)),'existing_predecessor_unchanged':not changed}
        with (HERE/'predecessor-integrity.after.json').open('x') as stream:json.dump(result,stream,indent=2,sort_keys=True)
        print(json.dumps(result))
        raise SystemExit(bool(changed))
