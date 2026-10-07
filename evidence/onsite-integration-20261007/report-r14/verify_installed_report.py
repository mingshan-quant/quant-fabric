"""Read the real installed bridge and sealed report without collecting or sending."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
from datetime import datetime, timezone

root = Path('/opt/quant-fabric')
spec = json.loads(Path(sys.argv[1]).read_bytes())
out = Path(sys.argv[2])
out.mkdir(exist_ok=False)
try:
    socket.socket(socket.AF_INET, socket.SOCK_STREAM)
except OSError:
    network_blocked = True
else:
    raise RuntimeError('NETWORK_ISOLATION_MISSING')
folder = root / '04_reports/operating_daily/qf-daily-20261007-bj0600'
files = [folder / n for n in ('current.json', 'seal.json', 'delivery.json', 'delivery_message.md')]
current = json.loads(files[0].read_bytes())
files += [folder / 'revisions/0001.json', folder / 'revisions/0001.md']
def pins():
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
before = pins()
entry = root / '10_scripts/operating_report.py'
module_spec = importlib.util.spec_from_file_location('operating_report', entry)
module = importlib.util.module_from_spec(module_spec)
sys.modules['operating_report'] = module
module_spec.loader.exec_module(module)
identity = module._QF_REPORT_CLOSURE_IDENTITY
assert identity['generation'] == 'new' and identity['files'] == spec['new']
report = json.loads((folder / 'revisions/0001.json').read_bytes())
end = module.stamp(report['window']['end'])
ready = module.read_ready(folder, end)
assert ready and ready[0] == report
assert module._main_delivery_bound(folder, report, end)
evidence = sys.modules['reporting_evidence']
refs, pointer_status = evidence.read_input_refs(root)
assert pointer_status['status'] == 'READ'
context = evidence.read_bindings(root, refs['source_bindings'],
                                observed_at=module.iso(datetime.now(timezone.utc)))
assert context['status'] == 'READ'
projection = evidence.project_bindings(report, context)
assert [r['status'] for r in projection['records']] == [
    'SOURCE_REPORTED_OBSERVATION', 'SOURCE_REPORTED', 'SOURCE_REPORTED']
assert not projection['canonical_metrics_changed']
assert before == pins()
result = {
    'schema': 'quant-fabric/installed-report-r14-readonly-verification/1',
    'status': 'PASS_ACTUAL_INSTALLED_BRIDGE_AND_SOURCE_POINTER',
    'at_utc': datetime.now(timezone.utc).isoformat(),
    'pid': os.getpid(), 'interpreter': sys.executable,
    'identity': identity, 'original_report_hashes_before_after': before,
    'input_pointer': refs, 'source_projection': projection,
    'network_socket_blocked': network_blocked,
    'send_generate_collect_called': False,
    'formal_acceptance_created': False,
    'natural_next_0600_0605': 'PENDING',
}
(out / 'RESULT.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'status': result['status'], 'spec_id': identity['spec_id'],
                  'result_sha256': hashlib.sha256((out / 'RESULT.json').read_bytes()).hexdigest()}))
