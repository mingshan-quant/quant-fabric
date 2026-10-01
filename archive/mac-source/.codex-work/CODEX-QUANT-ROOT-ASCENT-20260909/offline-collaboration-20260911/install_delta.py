"""CAS install/rollback under the existing mirror lock. Does not start a task."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
LIVE=HERE.parent/'knowledge'
sys.path.insert(0,str(LIVE))
import mac_handoff_pull as original
from publication_contract import atomic_write,digest,write_json,MISSION


def main():
    p=argparse.ArgumentParser();p.add_argument('--rollback',action='store_true');args=p.parse_args()
    files=['offline_reconcile.py','remote_handoff_reader.py','mac_handoff_pull.py']
    for name in files:compile((HERE/'stage'/name).read_bytes(),name,'exec')
    installed=[]
    with original.lock(LIVE/'runtime'):
        prior_hashes={}
        for receipt in sorted((HERE/'evidence').glob('installation*.json')):
            for row in json.loads(receipt.read_text()).get('files',[]):
                if 'sha256' in row:prior_hashes.setdefault(row['name'],set()).add(row['sha256'])
        for name in files:
            target=LIVE/name; pre=HERE/'preimage'/name; new=(HERE/'stage'/name).read_bytes()
            old=pre.read_bytes() if pre.exists() else None
            observed=target.read_bytes() if target.exists() else None
            if args.rollback:
                if observed != new and observed != old:raise RuntimeError('ROLLBACK_CAS_CONFLICT:'+name)
            elif (observed != old and observed != new and
                  (observed is None or digest(observed) not in prior_hashes.get(name,set()))):
                raise RuntimeError('INSTALL_CAS_CONFLICT:'+name)
            if observed is not None:
                history=HERE/'preimage'/(name+'.'+digest(observed))
                if not history.exists():history.write_bytes(observed)
        note=original.ENTRY;state=LIVE/'runtime/pull-state.json'
        for src,name in [(note,'entry-before.md'),(state,'state-before.json')]:
            dest=HERE/'preimage'/name
            if not dest.exists():dest.write_bytes(src.read_bytes())
        for name in (list(reversed(files)) if args.rollback else files):
            target=LIVE/name;pre=HERE/'preimage'/name
            content=pre.read_bytes() if args.rollback and pre.exists() else (HERE/'stage'/name).read_bytes()
            if args.rollback and not pre.exists():
                # Retain code as non-consumed recovery evidence; old launcher never imports it.
                installed.append({'name':name,'role':'UNCONSUMED_DELTA_RETAINED_FOR_AUDIT'});continue
            atomic_write(target,content)
            if digest(target.read_bytes())!=digest(content):raise RuntimeError('INSTALL_READBACK_FAILED')
            installed.append({'name':name,'sha256':digest(content)})
        receipt={'mission':MISSION,'at':datetime.now(timezone.utc).isoformat(),
            'action':'ROLLBACK_CODE_KEEP_HISTORY' if args.rollback else 'INSTALL_READ_ONLY_MIRROR_DELTA',
            'files':installed,'new_scheduler':False,'new_model_receiver':False,'approval_started':False,
            'note_source_identity_before':digest(note.read_bytes()),'state_identity_before':digest(state.read_bytes())}
        name='rollback.json' if args.rollback else 'installation.json'
        if (HERE/'evidence'/name).exists():
            name=name.replace('.json','-'+datetime.now(timezone.utc).strftime('%H%M%S%f')+'.json')
        write_json(HERE/'evidence'/name,receipt)
    print(json.dumps(receipt))

if __name__=='__main__':main()
