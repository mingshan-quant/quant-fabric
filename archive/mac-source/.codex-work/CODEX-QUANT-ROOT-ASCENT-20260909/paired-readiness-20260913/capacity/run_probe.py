"""Use the successor host guard; outputs restricted to this capacity branch."""
import importlib.util
import json
from pathlib import Path
import sys

B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('successor_context', B.parent/'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

if __name__ == '__main__':
    source, name = sys.argv[1:]
    assert Path(source).name == source and source.endswith('_remote.py')
    assert Path(name).name == name and name.endswith('.json')
    assert not (B/name).exists(), 'OUTPUT_EXISTS_NO_REPROBE'
    value = context.run((B/source).read_text(), 100)
    context.save('capacity/'+name, value)
    print(json.dumps({'output': str(B/name), 'bytes': (B/name).stat().st_size,
                      'at': value.get('at'), 'elapsed_seconds': value.get('elapsed_seconds')}))
