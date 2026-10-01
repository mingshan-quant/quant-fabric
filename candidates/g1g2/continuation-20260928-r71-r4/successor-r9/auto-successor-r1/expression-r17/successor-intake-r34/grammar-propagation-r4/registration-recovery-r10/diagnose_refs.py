"""Read-only, bounded reference comparison after an ambiguous registration."""
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
EPOCH = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/future-receiver-r7/freeze/successor11-terminal-r7-20261001'
CONTROL = ROOT / '09_configs/research_settlement_receiver_state/a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be'
seen = set()
differences = []
count = 0

def walk(value, origin):
    global count
    if isinstance(value, dict):
        if isinstance(value.get('path'), str) and isinstance(value.get('sha256'), str):
            key = (value['path'], value['sha256'])
            if key not in seen:
                seen.add(key)
                path = Path(key[0])
                path = path if path.is_absolute() else ROOT / path
                if path.is_relative_to(ROOT) and not any(s in path.name.lower() for s in ('.env', '.key')):
                    if not path.is_file() or path.resolve() != path or path.stat().st_size > 2097152:
                        differences.append(dict(origin=origin, path=str(path), reason='not_physical_bounded_file'))
                    else:
                        data = path.read_bytes()
                        actual = hashlib.sha256(data).hexdigest()
                        count += 1
                        if actual != key[1]:
                            differences.append(dict(origin=origin, path=str(path), expected=key[1], actual=actual))
        for item in value.values():
            walk(item, origin)
    elif isinstance(value, list):
        for item in value:
            walk(item, origin)

for name in ('main-input.json', 'manifest.json', 'receiver-config.proposed.json'):
    path = EPOCH / name
    walk(json.loads(path.read_bytes()), str(path))
for path in sorted((CONTROL / 'fresh-phases/adapter-register').glob('attempt-*/result.json')):
    walk(json.loads(path.read_bytes()), str(path))
print(json.dumps(dict(read_only=True, bounded_refs_checked=count, differences=differences), sort_keys=True))
