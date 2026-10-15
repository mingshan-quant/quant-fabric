"""Deterministic forward e9 source materializer. No app import or execution."""
from pathlib import Path
import hashlib
import difflib
HERE = Path(__file__).resolve().parent
source = HERE/'inputs/safe_task_ingestion.e9.py'
raw = source.read_bytes()
assert hashlib.sha256(raw).hexdigest() == 'da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65'
text = raw.decode()
replacements = [
('import argparse, fcntl, hashlib, json, os, re, sys\n',
 'import argparse, fcntl, hashlib, json, os, re, sys\nfrom qf_maintenance_admission_r1 import validate_raw as _maintenance_raw, apply_classification as _maintenance_apply\n'),
('def normalize_task(raw, source, protect_hot=False):',
 'def normalize_task(raw, source, protect_hot=False, maintenance_binding=None):\n    if maintenance_binding is not None:\n        _maintenance_raw(raw, source, maintenance_binding)'),
('    validate_task_semantics(rec)\n', '    validate_task_semantics(rec, maintenance_binding=maintenance_binding)\n'),
('def validate_task_semantics(rec):','def validate_task_semantics(rec, maintenance_binding=None):'),
('    validate_worker_release_pointer_task(rec)\n', '    validate_worker_release_pointer_task(rec, maintenance_binding=maintenance_binding)\n'),
('def validate_worker_release_pointer_task(rec):', 'def validate_worker_release_pointer_task(rec, maintenance_binding=None):'),
("            raise ValueError('bootstrap_self_update_schema_invalid:' + ','.join(errors))\n        return",
 "            raise ValueError('bootstrap_self_update_schema_invalid:' + ','.join(errors))\n        if maintenance_binding is not None:\n            _maintenance_apply(rec, manifest, maintenance_binding)\n        return"),
("\n                 payload_label='in_process', write_evidence=True, capacity_budget=None):",
 "\n                 payload_label='in_process', write_evidence=True, capacity_budget=None, maintenance_binding=None):"),
('return _ingest_tasks_locked(raw_tasks, source, protect_hot, dry_run, payload_label, write_evidence, capacity_budget)',
 'return _ingest_tasks_locked(raw_tasks, source, protect_hot, dry_run, payload_label, write_evidence, capacity_budget, maintenance_binding)'),
("\n                         payload_label='in_process', write_evidence=True, capacity_budget=None):",
 "\n                         payload_label='in_process', write_evidence=True, capacity_budget=None, maintenance_binding=None):"),
('            rec=normalize_task(raw, source, protect_hot)',
 '            rec=normalize_task(raw, source, protect_hot, maintenance_binding=maintenance_binding)'),
]
for old, new in replacements:
    assert text.count(old) == 1, (old, text.count(old))
    text = text.replace(old, new, 1)
compile(text, 'safe_task_ingestion.maintenance-r1.py', 'exec')
(HERE/'runtime/safe_task_ingestion.maintenance-r1.py').write_text(text)
(HERE/'SOURCE_DELTA.patch').write_text(''.join(difflib.unified_diff(raw.decode().splitlines(True), text.splitlines(True), fromfile='safe_task_ingestion.e9.py', tofile='safe_task_ingestion.maintenance-r1.py')))
