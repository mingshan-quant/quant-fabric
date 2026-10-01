"""Read-only exact-source abstention diagnostic; never alter evidence or dispatch."""
import hashlib
import importlib
import json
from pathlib import Path
import traceback
import types

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent.parent
PIN = 'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211'
SOURCE_PIN = 'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0'

def read(path):
    if path.resolve() != path or path.stat().st_size > 2097152:
        raise ValueError('diagnostic_physical_bound')
    data = path.read_bytes()
    return json.loads(data), {'path': str(path.relative_to(ROOT)), 'sha256': hashlib.sha256(data).hexdigest()}

def main():
    path = HERE.parent / 'installed_sources34.py'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('diagnostic_factory_pin')
    factory = types.ModuleType('_diagnostic_original_factory')
    factory.__file__ = str(path)
    exec(compile(raw, str(path), 'exec', dont_inherit=True), factory.__dict__)
    _, proof = factory.installed(ROOT, HERE.parent.parent / 'predecessor-source-r35/review/manifest.json', SOURCE_PIN)
    request, request_ref = read(ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-11/requests/001/request.json')
    decision, decision_ref = read(ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-11/requests/001/decision.json')
    evidence, evidence_ref = read(Path(decision['source_reference']['path']))
    if evidence_ref['sha256'] != decision['source_reference']['sha256']:
        raise ValueError('diagnostic_original_evidence_pin')
    ev = evidence.get('evidence', evidence)
    module = importlib.import_module('research_proposal_abstention')
    try:
        value = module._classify(ev, request['task']['params'])
        result = {'classified': value}
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError) as error:
        result = {'classification_failed': type(error).__name__, 'message': str(error),
            'trace': [{'file': f.filename, 'line': f.lineno, 'function': f.name, 'source': f.line}
                      for f in traceback.extract_tb(error.__traceback__)]}
    result.update(source_proof=proof, request=request_ref, evidence=evidence_ref, decision=decision_ref,
                  original_history_mutated=False, model_calls=0, registration=False)
    target = HERE / 'abstention-diagnostic.json'
    with target.open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(result))

if __name__ == '__main__':
    main()
