"""Persist raw target-runtime isolated tests before freezing a candidate."""
from datetime import datetime,timezone
import argparse
import subprocess
import prepare_operation as P


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--deployment',action='store_true')
    args=parser.parse_args()
    path=P.HERE/('deployment-test-results-r2.json' if args.deployment else 'test-results.json')
    names=('bind_and_deploy.py','test_deployment.py','operating_resource.py','operating_entry.py') if args.deployment else ('operating_resource.py','test_operating_resource.py','operating_entry.py')
    inputs=[P.ref(P.HERE/name) for name in names]
    if path.exists():
        existing=__import__('json').loads(P.raw(path))
        if existing['inputs']!=inputs or existing['exit_code']!=0:
            raise ValueError('existing_test_record_not_this_candidate')
        print('EXISTING_TARGET_TESTS_REUSED')
        return
    command=[str(P.ROOT/'06_services/cloud-hub-api/venv/bin/python'),'-B','-m','unittest','-v','test_deployment' if args.deployment else 'test_operating_resource']
    result=subprocess.run(command,cwd=P.HERE,text=True,capture_output=True,timeout=30)
    P.freeze(path,dict(schema_version='target_runtime_isolated_test_capture_v1',
        at=datetime.now(timezone.utc).isoformat(),inputs=inputs,command=command,
        exit_code=result.returncode,stdout=result.stdout,stderr=result.stderr,
        authority='Builder tests, not production behavior or independent signature'))
    if result.returncode!=0:raise ValueError('target_runtime_tests_failed')
    print(result.stderr[-500:])


if __name__=='__main__':main()
