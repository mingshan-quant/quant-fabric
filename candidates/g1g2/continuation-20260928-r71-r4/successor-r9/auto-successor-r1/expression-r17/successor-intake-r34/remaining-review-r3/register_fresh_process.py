"""Run the unchanged fenced registrar once in a clean interpreter."""
import hashlib
import json
from pathlib import Path
import sys
import types

sys.dont_write_bytecode = True
ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
PIN = 'cb147bba055a33475df598b606f816e2eabbfeeb19af1e6f122c9f69ea0a180a'
MANIFEST_PIN = '8393ccf3eb537e4ded14371088e164dcf89bf6d1726278ca7fdadc0438898eaf'

def main():
    intent_path = Path(sys.argv[1])
    if intent_path != HERE / 'consumption-intent-r2.json':
        raise ValueError('fresh_registrar:intent_scope')
    source_path = HERE.parent / 'qualification_adapter34.py'
    source = source_path.read_bytes()
    if hashlib.sha256(source).hexdigest() != PIN:
        raise ValueError('fresh_registrar:adapter_identity')
    adapter = types.ModuleType('_fresh_original_adapter')
    adapter.__file__ = str(source_path)
    exec(compile(source, str(source_path), 'exec', dont_inherit=True), adapter.__dict__)
    h, _ = adapter._module(ROOT / adapter.IDENTITY_PATH, adapter.IDENTITY_SHA).original(ROOT)
    intent = h.decode(h.read(intent_path))
    for key in ('manifest', 'signature', 'capture', 'resource', 'consumer_source',
                'registrar_entry', 'prior_attempt'):
        h.checked_ref(ROOT, intent[key])
    if (intent['manifest']['sha256'] != MANIFEST_PIN
            or ROOT / intent['registrar_entry']['path'] != Path(__file__).resolve()
            or intent['builder_signing'] is not False
            or intent['manual_economic_enqueue'] is not False
            or intent['old55_preserved'] is not True):
        raise ValueError('fresh_registrar:scope')
    result = adapter.register(ROOT, ROOT / intent['manifest']['path'],
                              ROOT / intent['signature']['path'], intent['registry_event_id'])
    print(json.dumps(result, ensure_ascii=False))

if __name__ == '__main__':
    main()
