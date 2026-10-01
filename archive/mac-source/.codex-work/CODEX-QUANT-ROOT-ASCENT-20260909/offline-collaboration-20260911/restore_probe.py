"""Execute restored preimage behavior in isolation against the real read-only Hub."""
from datetime import datetime,timezone
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'stage'))
from publication_contract import MISSION,digest,write_json

def main():
    with tempfile.TemporaryDirectory(dir=HERE,prefix='restore-') as tmp:
        root=Path(tmp)
        for name in ('mac_handoff_pull.py','remote_handoff_reader.py','publication_contract.py'):
            shutil.copy2(HERE/'preimage'/name,root/name)
        spec=importlib.util.spec_from_file_location('restored_mirror',root/'mac_handoff_pull.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        note=root/'note.md'; note.write_bytes((HERE/'preimage/entry-before.md').read_bytes())
        state=root/'runtime';state.mkdir()
        write_json(state/'pull-state.json',{'mission':MISSION,'entry_sha256':digest(note.read_bytes()),
                  'remote_sha256':None,'remote_revision':0})
        first=mod.pull_once(note,state)
        second=mod.pull_once(note,state)
        if first['status']!='UPDATED' or second['status']!='UNCHANGED':
            raise RuntimeError('RESTORED_BEHAVIOR_FAILED:'+json.dumps([first,second]))
        result={'at':datetime.now(timezone.utc).isoformat(),'restored_preimage_behavior':'PASS',
                'real_hub_read_only':True,'isolated_mac_note':True,'production_rollback_performed':False,
                'first':first,'second':second,'readback_sha256':digest(note.read_bytes()),
                'model_calls':0,'economic_attempts':0,'acceptance_class':'BUILDER_RECOVERY_TEST'}
        write_json(HERE/'evidence/restore-behavior.json',result)
        print(json.dumps(result))

if __name__=='__main__':main()
