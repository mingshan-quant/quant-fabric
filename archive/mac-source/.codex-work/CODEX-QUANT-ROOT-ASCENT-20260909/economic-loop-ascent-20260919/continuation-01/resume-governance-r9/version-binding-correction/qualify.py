"""Read-only real prospective publication preview; never dispatch or change registry."""
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

R = Path('/opt/quant-fabric')
N = Path(__file__).resolve().parent
sys.path.insert(0, str(R / '10_scripts'))
from research_development_publication import validate_published, checked_publication_plan


def main():
    source = N / 'candidate/research_program_controller.py'
    spec = importlib.util.spec_from_file_location('research_program_controller', source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    directory = R / '11_packages/research_supply/economic-loop-c01-governed-r9-child-01/requests/001'
    request = json.loads((directory / 'request.json').read_bytes())
    plan = json.loads((directory / 'publication-intent.json').read_bytes())
    plan, before, after = checked_publication_plan(directory, request, plan['program'])
    registry = R / '09_configs/research_programs_v1.json'
    if registry.read_bytes() not in (before, after):
        raise ValueError('unrelated_registry_change_reconcile')
    original = module.load
    module.load = lambda path: json.loads(after) if Path(path) == registry else original(path)
    program = original(R / plan['program']['path'])
    start = time.monotonic()
    try:
        result = validate_published(R, program, module)
    finally:
        module.load = original
    if registry.read_bytes() not in (before, after):
        raise ValueError('registry_changed_during_probe')
    print(json.dumps({'status': 'PASS', 'preview': result, 'elapsed': time.monotonic()-start,
                      'controller_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                      'request_sha256': hashlib.sha256((directory/'request.json').read_bytes()).hexdigest(),
                      'publication_intent': plan, 'production_writes': False,
                      'task_dispatch': False, 'independent_acceptance': False}))


if __name__ == '__main__':
    main()
