"""Read only three named Hub code files through the identity-gated transport."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("batch_context", BASE.parents[1] / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
result = context.run(r'''
import base64, datetime, hashlib, json
from pathlib import Path
root = Path('/opt/quant-fabric/10_scripts')
result = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'files': {}}
for name in ('hub_canonical_accept.py', 'canonical_delivery_registry.py', 'active_root_contract.py'):
    path = root / name
    if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise RuntimeError('missing or oversized named source: ' + name)
    raw = path.read_bytes()
    result['files'][name] = {'remote_path': str(path), 'bytes': len(raw),
        'sha256': hashlib.sha256(raw).hexdigest(), 'mode': oct(path.stat().st_mode & 0o777),
        'raw_base64': base64.b64encode(raw).decode()}
print(json.dumps(result))
''', 60)
(BASE / "preimage").mkdir(exist_ok=True)
for name, entry in result["files"].items():
    raw = base64.b64decode(entry.pop("raw_base64"))
    assert hashlib.sha256(raw).hexdigest() == entry["sha256"]
    with (BASE / "preimage" / name).open("xb") as stream:
        stream.write(raw)
result["remote_mutations"] = False
with (BASE / "source-capture.json").open("x") as stream:
    json.dump(result, stream, indent=2)
    stream.write("\n")
print(json.dumps(result, indent=2))
