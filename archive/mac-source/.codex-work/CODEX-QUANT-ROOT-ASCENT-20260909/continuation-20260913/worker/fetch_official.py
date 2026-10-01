"""Download selected public upstream sources, never execute them."""
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

B = Path(__file__).resolve().parent/'official'
TAG = 'dsh-v0.1.5-rc.1'
FILES = [
    'apps/cli/src/dump-config.ts', 'apps/cli/src/profile-boot.ts',
    'apps/cli/src/profile.ts', 'apps/cli/src/index.ts',
    'packages/util/home-paths/src/index.ts',
    'packages/core/agent-default-model/src/index.ts',
    'packages/bundle/base/cordis.patch.yml',
    'packages/bundle/headless/cordis.patch.yml',
]

if __name__ == '__main__':
    index = {}
    for rel in sys.argv[1:] or FILES:
        url = 'https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/'+TAG+'/'+rel
        try:
            with urllib.request.urlopen(url, timeout=25) as r:
                data = r.read(512*1024+1)
            assert len(data)<=512*1024
        except Exception as exc:
            print(rel, type(exc).__name__)
            continue
        dst=B/rel
        dst.parent.mkdir(parents=True,exist_ok=True)
        dst.write_bytes(data)
        index[rel]={'url':url,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
    print(json.dumps(index,indent=2))
