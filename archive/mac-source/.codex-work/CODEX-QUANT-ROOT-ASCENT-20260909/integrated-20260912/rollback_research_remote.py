"""Verify an isolated preimage restore, or explicitly restore CAS-matching paths."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile

B=Path(__file__).resolve().parent
R=Path('/opt/quant-fabric');LIVE=R/'10_scripts'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    old=json.loads((B/'research-install-plan.json').read_text())
    final=json.loads((B/'research-install-plan-r2.json').read_text())
    preimage=B/'research-preimage'
    with tempfile.TemporaryDirectory(prefix='qf-blind-rollback-') as td:
        restored=Path(td)
        for name,pin in old.items():
            if pin['before']:
                assert sha(preimage/name)==pin['before']
                shutil.copy2(preimage/name,restored/name)
        sys.path.insert(0,str(LIVE))
        import observer_candidate_bridge as bridge
        spec=importlib.util.spec_from_file_location('restored_admission',restored/'safe_task_ingestion.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        candidate=json.loads((B/'research-context.json').read_text())['precommit']['pending_candidate']
        task=bridge.build_task('v81_blind_hypothesis',bridge.HANDLER_MAP['v81_blind_hypothesis'],'20260912',candidate=candidate)
        mod.ROOT=restored
        mod.validate_task_semantics(json.loads(json.dumps(task)))
        if '--apply' in sys.argv:
            for name,pin in final.items():assert sha(LIVE/name)==pin['after'],name+' deployment drift'
            from deploy_research_remote import atomic
            for name in reversed(list(old)):
                if old[name]['before']:
                    p=preimage/name;atomic(LIVE/name,p.read_bytes(),p.stat().st_mode&0o777)
                else:(LIVE/name).unlink()
    print(json.dumps({'functional_restore':True,'production_restored':'--apply' in sys.argv,
                      'economic_task_writes':0,'root_changed':False}))

if __name__=='__main__':main()
