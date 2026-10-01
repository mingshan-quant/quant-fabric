"""Freeze only explicit local DSL candidate bytes for self-contained fixture tests."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

def main():
    source = HERE.parent / 'expression-r17/candidate/10_scripts'
    rows = []
    total = 0
    for path in sorted(source.glob('*.py')):
        assert path.resolve() == path and path.stat().st_size <= 524288
        raw = path.read_bytes()
        total += len(raw)
        assert total <= 2097152
        rows.append(dict(name=path.name, source_path=str(path), bytes=len(raw),
                         sha256=hashlib.sha256(raw).hexdigest(), text=raw.decode()))
    value = dict(schema_version='receiver17_local_test_inputs_v1', authority=False, files=rows)
    data = (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
    target = HERE/'test-inputs.json'
    with target.open('xb') as stream:
        stream.write(data)
    print(json.dumps(dict(path=str(target),sha256=hashlib.sha256(data).hexdigest(),files=len(rows))))

if __name__ == '__main__':
    main()
