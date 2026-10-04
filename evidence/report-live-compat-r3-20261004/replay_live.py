"""Replay closed real report bytes only; never recollect or send a report."""
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from replay_support import INPUTS, SOURCE_ID, code, original_report, verify_originals


def replay():
    manifest = verify_originals()
    report = original_report()
    original_md = (INPUTS / 'report-originals/revisions/0001.md').read_bytes()
    pointer = json.loads((INPUTS / 'report-originals/current.json').read_bytes())
    delivery = json.loads((INPUTS / 'report-originals/delivery.json').read_bytes())
    assert pointer['source_identity'] == report['source_identity'] == delivery['source_identity'] == SOURCE_ID
    versions = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for version in ('live', 'pr8', 'r2', 'r3'):
            with code(version) as module:
                folder = module.directory(root / version, module.stamp(report['window']['end']))
                shutil.copytree(INPUTS / 'report-originals', folder)
                # Mac fresh reports this actual delivery path has these exact
                # already-pinned MD bytes. This copy is only a temporary fixture.
                (folder / 'delivery_message.md').write_bytes(original_md)
                rendered = module.render_markdown(report).encode()
                ready = module.read_ready(folder, module.stamp(report['window']['end']))
                versions[version] = {
                    'closed_fact_identity': module.closed_fact_identity(report),
                    'rendered_md_sha256': hashlib.sha256(rendered).hexdigest(),
                    'exact_original_md': rendered == original_md,
                    'read_ready': ready is not None,
                }
                if version == 'r2':
                    (folder / 'delivery_message.md').unlink()
                    versions[version]['without_actual_delivery_copy_ready'] = module.read_ready(folder, module.stamp(report['window']['end'])) is not None
    return {
        'schema': 'quant-fabric/report-closed-original-replay/1',
        'input_commit': '477572d866d40365dc6258ad54759bc0a624594c',
        'input_manifest_sha256': '5ecf68199d16d4f50ef0c9e16a62ef9f1e0032ea3cbc590abb4f3eeba49791a0',
        'input_files': len(manifest['files']), 'input_bytes': sum(f['bytes'] for f in manifest['files']),
        'source_identity': SOURCE_ID, 'versions': versions,
        'delivery_observation': {'status': delivery['status'], 'transport_success': delivery['transport_receipt']['success'],
                                 'delivered': delivery['transport_receipt']['delivered'], 'verified': delivery['transport_receipt']['verified']},
        'originals_changed': False, 'collector_calls': 0, 'sender_calls': 0, 'child_calls': 0,
        'actual_delivery_copy_provenance': {'source_commit': '477572d866d40365dc6258ad54759bc0a624594c',
            'source_path': 'evidence/live-review-and-report-bindings-20261004-r1/report-originals/revisions/0001.md',
            'reported_physical_path': '/opt/quant-fabric/04_reports/operating_daily/qf-daily-20261004-bj0600/delivery_message.md',
            'bytes': 4272, 'sha256': '7ffa0c46debcb4da3251ed19b1ea4b187660b6b2147623acc3bba4f9af40008f',
            'basis': 'original Mac fresh same-task message; no duplicate source export; isolated fixture only'},
        'report_runtime_delta': 'TWO_DISPLAY_FUNCTIONS_ONLY; existing r2 getter already authenticates the real legacy delivery pair; r3 also reproduces the exact old MD directly',
        'raw_collector_replay': 'NOT_RUN_RAW_522642B_NOT_INCLUDED',
        'natural_delivery': 'NOT_RUN; existing SENT receipt is not end-to-end verified',
        'performance_15s': 'NOT_TESTED', 'production_execution': False,
    }


if __name__ == '__main__':
    print(json.dumps(replay(), ensure_ascii=False, indent=2))
