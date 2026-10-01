"""Read one review's own bounded artifacts; never trigger or approve a review."""
import hashlib
import json
from context import B, REMOTE, run


def main():
    result = run('BASE=' + repr(REMOTE) + r'''
import datetime,hashlib,json,os
from pathlib import Path
D=Path(BASE)/'independent-review-03'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for name in ('launch.json','process.json','intake.json','P0.json','P1.json','P2.json',
             'decision.json','governance-intake.json','canonical-recording.json',
             'canonical-receipt.json','exit.json'):
 p=D/name
 if p.is_file():
  assert p.stat().st_size <= 2*1024*1024
  raw=p.read_bytes();out['files'][name]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
p=D/'native-output.private.log'
if p.is_file():
 out['log_bytes']=p.stat().st_size
 if 'exit.json' in out['files']:
  assert p.stat().st_size<=4*1024*1024
  raw=p.read_bytes();out['files'][p.name]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
print(json.dumps(out))
''', limit=40)
    dest = B / 'independent-review-03'
    dest.mkdir(exist_ok=True)
    done = 'exit.json' in result['files']
    summary = {'at': result['at'], 'complete': done, 'files': list(result['files']),
               'log_bytes': result.get('log_bytes', 0)}
    if done:
        for name, row in result['files'].items():
            raw = row['text'].encode()
            assert len(raw) == row['bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256']
            p = dest / name
            if p.exists():
                assert p.read_bytes() == raw, 'completed review drift: ' + name
            else:
                p.open('xb').write(raw)
                p.chmod(0o600)
        receipt = dest / 'COLLECTED.json'
        if not receipt.exists():
            receipt.open('x').write(json.dumps({**result, 'files': {k: {a: b for a, b in v.items() if a != 'text'} for k, v in result['files'].items()}}, indent=2))
        for name in ('decision.json', 'governance-intake.json', 'canonical-recording.json', 'exit.json'):
            if name in result['files']:
                summary[name] = json.loads(result['files'][name]['text'])
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
