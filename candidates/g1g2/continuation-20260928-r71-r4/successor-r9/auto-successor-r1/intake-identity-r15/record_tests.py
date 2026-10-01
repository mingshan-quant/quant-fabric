"""Raw target-runtime tests, not independent acceptance or market evidence."""
from datetime import datetime,timezone
import subprocess
import prepare_operation as P


def main():
    names=('operating_resource.py','operating_entry.py','prepare_native_intake22.py',
        'qualification_adapter22.py','handoff22.py','recovery_binding.py','run_recovery.py',
        'bind_and_deploy.py','test_operating_resource.py','test_recovery.py','test_deployment.py')
    command=[str(P.ROOT/'06_services/cloud-hub-api/venv/bin/python'),'-B','-m','unittest','-v',
        'test_operating_resource','test_recovery','test_deployment']
    result=subprocess.run(command,cwd=P.HERE,capture_output=True,text=True,timeout=30)
    record=dict(schema_version='target_runtime_isolated_test_capture_v1',at=datetime.now(timezone.utc).isoformat(),
        inputs=[P.ref(P.HERE/n) for n in names],command=command,exit_code=result.returncode,
        stdout=result.stdout,stderr=result.stderr,authority='Builder tests, not real HMAC or independent signature')
    P.freeze(P.HERE/'test-results.json',record)
    if result.returncode or 'expected failures=' in result.stderr:raise ValueError('tests_not_all_supported')
    print(result.stderr[-500:])


if __name__=='__main__':main()
