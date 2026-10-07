"""Replay actual sealed bytes against fixed R14 without external side effects."""
import copy
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
CANDIDATE = ROOT / 'evidence/report-legacy-json-types-r14-20261007'
ORIGINALS = ROOT.parent / 'report-r13/current-originals'
OUT = ROOT / 'qualified-replay'
OUT.mkdir(exist_ok=False)
LAB = OUT / 'isolated-root'
shutil.copytree(ORIGINALS / '04_reports', LAB / '04_reports')
sources = Path('/Users/dengmingshan/Documents/Codex/2026-10-03/task/daily-r11-integration-20261007/original-sources')
inputs = LAB / '14_ledgers/report_source_inputs/r13-20261007'
inputs.mkdir(parents=True)
for name in ('runtime825a.json', 'owner-fee-source.json'):
    shutil.copyfile(sources / name, inputs / name)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def ref(path):
    return {'path': path.relative_to(LAB).as_posix(), 'sha256': sha(path.read_bytes())}

receipt = LAB / '04_reports/github_delivery_receiver_install/receipt.json'
transaction = json.loads(receipt.read_bytes())['transaction']
witness = receipt.parent / ('transaction-' + transaction + '.json')
index = {'schema': 'quant-fabric/report-source-bindings/1', 'records': [
    {'id': 'runtime825a', 'kind': 'runtime_state_return', 'source': ref(inputs / 'runtime825a.json')},
    {'id': 'receiver-current', 'kind': 'receiver_install', 'source': ref(receipt), 'witness': ref(witness)},
    {'id': 'owner-specific-source24', 'kind': 'owner_fee_source', 'source': ref(inputs / 'owner-fee-source.json')},
]}
index_path = inputs / 'source-bindings.json'
index_path.write_text(json.dumps(index, sort_keys=True, indent=2) + '\n')
pointer = {'schema': 'quant-fabric/report-input-refs/1', 'evidence_index': None, 'source_bindings': ref(index_path)}
(LAB / '14_ledgers/operating_report_inputs.json').write_text(json.dumps(pointer, sort_keys=True, indent=2) + '\n')
before = {p.relative_to(ORIGINALS).as_posix(): sha(p.read_bytes()) for p in ORIGINALS.rglob('*') if p.is_file()}
denials = []

def audit(event, args):
    if event in {'subprocess.Popen', 'os.system', 'os.fork', 'os.posix_spawn', 'socket.connect', 'socket.bind', 'socket.getaddrinfo', 'socket.sendto'}:
        denials.append(event)
        raise PermissionError('NO_NETWORK_OR_SUBPROCESS')
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).absolute()
        mode, flags = args[1:3]
        writing = isinstance(mode, str) and any(c in mode for c in 'wax+')
        writing = writing or isinstance(flags, int) and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        if str(path).startswith('/opt/quant-fabric/') or writing and not path.is_relative_to(OUT):
            denials.append('LIVE_PATH_OR_EXTERNAL_WRITE')
            raise PermissionError('SAVED_BYTES_AND_OUTPUT_ONLY')

sys.addaudithook(audit)
sys.dont_write_bytecode = True
sys.path.insert(0, str(CANDIDATE / 'candidate'))
source_index = json.loads((CANDIDATE / 'source-index.json').read_bytes())
pins = {row['path']: row for row in source_index['runtime_closure']}
loaded = []
for name in ('reporting_snapshot', 'reporting_dimensions', 'reporting_evidence', 'reporting_front', 'operating_report'):
    module = importlib.import_module(name)
    path = Path(module.__file__).resolve()
    expected = CANDIDATE / 'candidate' / (name + '.py')
    pin = pins['candidate/' + name + '.py']
    raw = path.read_bytes()
    assert path == expected and sha(raw) == pin['sha256'] and len(raw) == pin['size_bytes']
    loaded.append({'module': name, 'sha256': sha(raw), 'size_bytes': len(raw)})
op = sys.modules['operating_report']
evidence = sys.modules['reporting_evidence']
front = sys.modules['reporting_front']
folder = LAB / '04_reports/operating_daily/qf-daily-20261007-bj0600'
raw = (folder / 'revisions/0001.json').read_bytes()
md = (folder / 'revisions/0001.md').read_bytes()
report = json.loads(raw)
end = op.stamp(report['window']['end'])
ready = op.read_ready(folder, end)
assert ready and ready[0] == report and ready[1] == md
assert op._main_delivery_bound(folder, report, end)
assert report['seal'] == json.loads((folder / 'seal.json').read_bytes())
assert op.digest(report['source_watermarks']) == report['source_identity']
refs, pointer_status = evidence.read_input_refs(LAB)
assert pointer_status['status'] == 'READ'
context = evidence.read_bindings(LAB, refs['source_bindings'], observed_at=op.iso(datetime.now(timezone.utc)))
assert context['status'] == 'READ' and len(context['records']) == 3, context
assert [r['status'] for r in context['records']] == ['SOURCE_REPORTED_OBSERVATION', 'SOURCE_REPORTED', 'SOURCE_REPORTED'], context
projected = evidence.project_bindings(report, context)
combined = copy.deepcopy(report)
combined['report_source_context'] = projected
combined['owner_first_screen'] = front.first_screen(combined, op.owner_operating_summary(combined))
assert combined['metrics'] == report['metrics'] and combined['source_identity'] == report['source_identity']
assert not projected['canonical_metrics_changed'] and not projected['full_mission_coverage_complete']
assert before == {p.relative_to(ORIGINALS).as_posix(): sha(p.read_bytes()) for p in ORIGINALS.rglob('*') if p.is_file()}
(OUT / 'candidate-context-view.md').write_text(op.render_markdown(combined))
(OUT / 'candidate-source-context.json').write_text(json.dumps(projected, ensure_ascii=False, indent=2) + '\n')
result = {
    'schema': 'quant-fabric/r14-actual-sealed-report-replay/1',
    'status': 'PASS_REAL_SEALED_CUSTODY_AND_THREE_SOURCE_CONTEXTS',
    'observed_at_utc': datetime.now(timezone.utc).isoformat(),
    'payload_commit': '3376241156982e88d5edee58a2aee109f037f0d9',
    'loaded': loaded,
    'report_id': report['report_id'], 'revision': report['revision'],
    'original_json': {'size_bytes': len(raw), 'sha256': sha(raw)},
    'original_markdown': {'size_bytes': len(md), 'sha256': sha(md)},
    'actual_current_seal_MAIN_and_read_ready': True,
    'source_statuses': [{'kind': r['kind'], 'status': r['status'], 'period': r['period']} for r in projected['records']],
    'input_pointer_candidate_only': pointer,
    'originals_unchanged': True, 'canonical_metrics_changed': False,
    'full_mission_coverage_complete': False,
    'python_audit_observer_only_not_OS_sandbox': True, 'audit_denials': denials,
    'provider_or_worker_calls': 0, 'production_deployment': False,
    'send_collect_or_generate_called': False, 'independent_acceptance': False,
}
(OUT / 'REPLAY_RESULT.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(result, ensure_ascii=False))
