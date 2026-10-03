"""Pure versioned V2 assembly. No future receipt needed to construct inputs.

Reuses the exact original assembler; all aliases name bounded, hash-checked
historical offline files, never an installed or independently accepted epoch.
"""
import hashlib
import json
from pathlib import Path
import types

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent / 'assemble_transport_candidate.py'
ORIGINAL_SHA = 'f6b65e562b88363fc67dea24f8d3cc6345cd068fa5bbd3a7328ad1e5a623ecd0'
REL = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/transport-qualified-r1'


def retained():
    body = ORIGINAL.read_bytes()
    if hashlib.sha256(body).hexdigest() != ORIGINAL_SHA:
        raise ValueError('transport_qualified:original_assembler_pin')
    value = types.ModuleType('_fixed_transport_assembler')
    value.__file__ = str(ORIGINAL)
    exec(compile(body, str(ORIGINAL), 'exec', dont_inherit=True), value.__dict__)
    return value


def original():
    value = retained()
    index = json.loads((HERE / 'inputs/index.json').read_bytes())
    paths = {}
    for key, row in index['aliases'].items():
        path = HERE / 'inputs' / row['file']
        value.require(path.is_file(), 'missing_offline_input:' + key + ':sha256=' + row['sha256'])
        raw = path.read_bytes()
        value.require(path.resolve() == path and len(raw) == row['bytes']
                      and value.sha(raw) == row['sha256'], 'offline_input_pin:' + key)
        paths[key] = path
    class Aliases:
        def __truediv__(self, key):
            return paths[str(key)]
    value.HERE, value.REL = HERE, REL
    value.CAPTURE = HERE / 'inputs'
    value.PREIMAGE = Aliases()
    value.R4 = Aliases()
    return value


def build():
    return original().build()


def assemble():
    a = original()
    # The retained pure assembler labels missing historical review resources.
    # Construction remains unsigned; adoption uses the separate engineering
    # permission in qualified_deploy, never a new research allocation.
    plan = a.assemble()
    return dict(plan=plan, engineering_candidate=True, production_written=False,
                qualification='PENDING_REAL_INDEPENDENT_ACCEPTANCE',
                runtime_admission='HELD; separate current runtime acceptance mandatory')


if __name__ == '__main__':
    print(json.dumps(assemble(), sort_keys=True))
