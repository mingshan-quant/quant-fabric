"""Installed-venv ASGI import only; execute inside the reviewed readonly namespace."""
import hashlib
import importlib
import json
from pathlib import Path
import sys
import types

ROOT = Path('/opt/quant-fabric')
RUN = ROOT / '11_packages/research_supply/run-source-e9c577d246ad8604b8ecdfe4f5a485a941fce246d69d1ebfff3de95db5165ac6'
OWNER = ROOT / '11_packages/research_supply/api-finite-effect-20261014/owners/25ae7176b48317a9b9cc24a5d7254a63bda6cc914792d910bfdd1f459ab9b0d7.json'


def read(path, pin):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError('smoke_source_identity:' + path.name)
    return raw


def main():
    profile = json.loads(read(RUN / 'profile.json', 'a40ac5a696da6c08df72bb11371e7f007de5318a5fd1c963ff2ac12bc556f7b9'))
    owners = json.loads(read(OWNER, '25ae7176b48317a9b9cc24a5d7254a63bda6cc914792d910bfdd1f459ab9b0d7'))
    helper_path = RUN / 'runtime/research_run_profile.py'
    helper = types.ModuleType('_qf_run_profile_entry')
    helper.__file__ = str(helper_path)
    raw = read(helper_path, profile['profiles']['control']['research_run_profile.py'])
    exec(compile(raw, str(helper_path), 'exec', dont_inherit=True), helper.__dict__)
    helper.install(ROOT, profile, profile['profiles']['control'], owners['import_modules'])
    application = importlib.import_module('main')
    if application.API_LOADED_SOURCE_SHA256 != '9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba':
        raise ValueError('smoke_actual_main_identity')
    expected = {'/api/task/D-finite-effect-v2-register', '/api/task/D-finite-effect-v2-readback',
                '/api/task/D-finite-effect-current-mediated-cut'}
    observed = {r.path for r in application.app.routes}
    if not expected <= observed:
        raise ValueError('smoke_routes_missing')
    for name in ('qf_d_finite_effect_protocol_v2', 'qf_d_finite_effect_hub_v2', 'qf_d_finite_effect_mediated_hub_v2'):
        module = importlib.import_module(name)
        ref = RUN / 'runtime' / (name + '.py')
        raw = read(ref, profile['profiles']['result'][name + '.py'])
        if Path(module.__file__) != ref or module._QF_VERIFIED_SOURCE_SHA != hashlib.sha256(raw).hexdigest():
            raise ValueError('smoke_actual_producer_loading')
    own = sys.modules['qf_d_finite_effect_hub_v2'].source(vars(application))
    producer_pins = sys.modules['qf_d_finite_effect_mediated_hub_v2'].module_identity()
    schema = application.app.openapi()
    print(json.dumps({'status': 'ASGI_PROFILE_IMPORT_AND_PRODUCER_BINDING_PASS',
                      'API_source_sha256': own, 'producer_sources': producer_pins,
                      'routes': sorted(expected), 'openapi_route_count': len(schema['paths']),
                      'startup_events_called': False, 'http_calls': 0, 'canonical_writes': 0,
                      'Provider_calls': 0, 'production_acceptance': False}))


if __name__ == '__main__':
    main()
