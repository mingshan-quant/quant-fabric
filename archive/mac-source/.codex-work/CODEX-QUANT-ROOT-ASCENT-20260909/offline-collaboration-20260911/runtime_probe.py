"""Real fixed-target read-only receipt, plus official local CLI reachability."""
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'stage'))
import mac_handoff_pull as pull
from publication_contract import digest

def main():
    cutoff=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    result=pull.ssh_read(None)
    if not result.get('host_identity_verified') or not result.get('reconciliation'):
        raise RuntimeError('REAL_READ_RECONCILIATION_UNPROVEN: '+str(result.get('status')))
    evidence=HERE/'evidence';evidence.mkdir(exist_ok=True)
    path=evidence/('hub-read-'+cutoff+'.json')
    path.write_text(json.dumps(result,indent=2,ensure_ascii=True)+'\n')
    cli='/Applications/ChatGPT.app/Contents/Resources/codex'
    probes=[]
    for args in ([cli,'--version'],[cli,'app-server','daemon','version']):
        p=subprocess.run(args,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
        probes.append({'command':args,'returncode':p.returncode,'stdout':p.stdout[:2000],'stderr':p.stderr[:2000]})
    (evidence/('official-entry-'+cutoff+'.json')).write_text(json.dumps({
        'at':cutoff,'probes':probes,'exact_thread':'019e40ff-ce83-7791-9a83-5768cfa08586',
        'new_daemon_started':False,'new_turn_started':False,'account_identity':'NOT_OBTAINED_NO_CONNECTED_OFFICIAL_DAEMON',
        'auto_model_receiving':'NOT_ENABLED_FAIL_CLOSED'},indent=2)+'\n')
    print(json.dumps({'path':str(path),'sha256':digest(path.read_bytes()),
        'current':result['reconciliation']['current'],'counts':result['reconciliation']['counts'],
        'gaps':result['reconciliation']['gaps']}))

if __name__=='__main__':main()
