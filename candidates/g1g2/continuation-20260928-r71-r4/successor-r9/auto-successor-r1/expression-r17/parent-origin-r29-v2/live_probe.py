"""Fresh loaded identity plus original paid proposal full inert materialization."""
import hashlib
import importlib
import json
from pathlib import Path
ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent
def main():
    import research_development_supply as S
    import research_supply_migration as M
    import research_supply_versions as V
    scope=S.load(HERE/'review/consumer_migration_scope.json');policy=S.load(S.checked(ROOT,scope['policy']))
    if M.resolve(ROOT,policy)!=scope:raise ValueError('current_scope')
    V.verify_current(ROOT,policy);S._proposal_interface(policy,ROOT)
    for name,pin in scope['replacement_source_pins'].items():
        mod=importlib.import_module(name[:-3])
        if getattr(mod,'_QF_VERIFIED_SOURCE_SHA',None)!=pin or hashlib.sha256((ROOT/'10_scripts'/name).read_bytes()).hexdigest()!=pin:
            raise ValueError('loaded_identity:'+name)
    import importlib.util
    spec=importlib.util.spec_from_file_location('_full_offline_r29',HERE/'full_probe.py')
    P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P);P.main()
if __name__=='__main__':main()
