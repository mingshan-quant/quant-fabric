"""Install inert-until-authorized paired support in the existing Hub consumer."""
import hashlib
import json
from pathlib import Path
import sys
from context import B, REMOTE, run, save, stage_files

if __name__ == '__main__':
    mode=sys.argv[1]
    delivery=json.loads((B/'hub-paired/STAGED-DELIVERY-R2.json').read_bytes())
    manifest=json.loads((B/'hub-paired'/delivery['final_verification_manifest']['path']).read_bytes())
    rows=[{'target':r['deploy_relative_path'],'source':str(Path(r['staged']).relative_to(B)),
           'before_sha256':r['preimage_sha256'],'after_sha256':r['sha256']} for r in manifest['changes']]
    core=B/'paired/qf_paired_calibration.py'
    assert hashlib.sha256(core.read_bytes()).hexdigest()==delivery['tested_dependency_identity']['qf_paired_calibration.py']
    rows.insert(0,{'target':'10_scripts/qf_paired_calibration.py','source':str(core.relative_to(B)),
                  'before_sha256':None,'after_sha256':hashlib.sha256(core.read_bytes()).hexdigest()})
    order=['qf_paired_calibration.py','paired_research_contract.py','paired_program_runtime.py',
           'research_program_controller.py','worker_dispatch_gate.py','safe_task_ingestion.py']
    rows.sort(key=lambda r:order.index(Path(r['target']).name))
    plan={'batch':'paired-hub','root_pointer_sha256':'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d',
          'existing_locks':['/run/lock/quant-fabric-canonical-control-cycle.lock',
                            '/opt/quant-fabric/14_ledgers/.research_program_admission.lock'], 'files':rows}
    save('paired-hub-plan.json',plan)
    stage_files([B/'deploy_hub_delta.py',B/'paired-hub-plan.json']+[B/r['source'] for r in rows])
    result=run('BASE='+repr(REMOTE)+'\nMODE='+repr(mode)+r'''
from pathlib import Path
import json,subprocess,sys
B=Path(BASE)
p=subprocess.run([sys.executable,'-B',str(B/'deploy_hub_delta.py'),'--stage',BASE,
 '--plan',str(B/'paired-hub-plan.json'),'--mode',MODE],capture_output=True,text=True,timeout=60)
print(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}))
''')
    save('paired-hub-'+mode+'-transport.json',result)
    print(json.dumps(result))
    assert result['returncode']==0
