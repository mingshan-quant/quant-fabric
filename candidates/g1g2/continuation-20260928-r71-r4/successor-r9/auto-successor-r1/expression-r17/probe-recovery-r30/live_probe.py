"""Qualified loaded source check, then the unchanged R29 inert full probe."""
import hashlib
import importlib
import importlib.util
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent

def main():
    import research_development_supply as S
    import research_supply_migration as M
    import research_supply_versions as V
    scope = S.load(HERE / 'review/consumer_migration_scope.json')
    policy = S.load(S.checked(ROOT, scope['policy']))
    if M.resolve(ROOT, policy) != scope:
        raise ValueError('current_scope')
    V.verify_current(ROOT, policy)
    S._proposal_interface(policy, ROOT)
    for name, pin in scope['replacement_source_pins'].items():
        module = importlib.import_module(name[:-3])
        if (getattr(module, '_QF_VERIFIED_SOURCE_SHA', None) != pin
                or hashlib.sha256((ROOT / '10_scripts' / name).read_bytes()).hexdigest() != pin):
            raise ValueError('loaded_identity:' + name)
    spec = importlib.util.spec_from_file_location(
        '_full_offline_r29', HERE.parent / 'parent-origin-r29-v2/full_probe.py')
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    probe.main()

if __name__ == '__main__':
    main()
