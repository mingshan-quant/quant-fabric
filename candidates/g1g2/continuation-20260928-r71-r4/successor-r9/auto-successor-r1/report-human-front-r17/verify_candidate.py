"""Builder verification; --check-live only reads SSH source pins, never producer/sender."""
import copy
from datetime import datetime, timezone
import difflib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import subprocess
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / 'candidate/10_scripts'), str(HERE / 'preimage/10_scripts')]
import operating_report as candidate
import test_human_front


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    evidence = HERE / 'evidence'
    evidence.mkdir(exist_ok=True)
    if '--check-live' in sys.argv:
        paths = {str(p): HERE / 'preimage/10_scripts' / p.name for p in
                 (Path('/opt/quant-fabric/10_scripts') / name for name in
                  ('operating_report.py', 'reporting_snapshot.py', 'reporting_dimensions.py'))}
        for name in ('0001.json', '0001.md'):
            paths['/opt/quant-fabric/04_reports/operating_daily/qf-daily-20260930-bj0600/revisions/' + name] = HERE / 'preimage/04_reports' / name
        observed = datetime.now(timezone.utc).isoformat()
        args = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12', 'cloud-hub-01',
                'sha256sum ' + ' '.join(paths)]
        process = subprocess.run(args, capture_output=True, text=True, timeout=60, check=True)
        matches = {}
        for line in process.stdout.splitlines():
            digest, remote = line.split(maxsplit=1)
            matches[remote] = {'remote_sha256': digest, 'copied_sha256': sha(paths[remote].read_bytes()),
                               'matches': digest == sha(paths[remote].read_bytes())}
        pins = {'authority': 'READ_ONLY_SSH_BYTE_PIN_NOT_ACCEPTANCE', 'observed_at': observed,
                'host': 'cloud-hub-01', 'command': args, 'source_pins': matches}
        (evidence / 'remote-source-pins.json').write_text(json.dumps(pins, indent=2) + '\n', encoding='utf-8')
        if len(matches) != len(paths) or not all(row['matches'] for row in matches.values()):
            raise AssertionError('PRODUCTION_PREIMAGE_DRIFT_REBASE_REQUIRED')
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_human_front)
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    (evidence / 'tests.txt').write_text(stream.getvalue(), encoding='utf-8')
    raw = (HERE / 'preimage/04_reports/0001.json').read_bytes()
    report = json.loads(raw)
    before = copy.deepcopy(report)
    # No live filesystem publication status can contaminate either layout.
    with patch.object(candidate, '_publication_status_line', side_effect=AssertionError('LIVE_STATUS_READ')):
        rendered = candidate.render_markdown(report)
    if report != before:
        raise AssertionError('INPUT_MUTATED')
    (evidence / 'candidate-20260930.md').write_text(rendered, encoding='utf-8')
    front = '\n'.join(candidate._owner_first_screen(report)).strip() + '\n'
    (evidence / 'first-screen-20260930.md').write_text(front, encoding='utf-8')
    old_path = HERE / 'preimage/10_scripts/operating_report.py'
    new_path = HERE / 'candidate/10_scripts/operating_report.py'
    diff = ''.join(difflib.unified_diff(old_path.read_text().splitlines(True), new_path.read_text().splitlines(True),
                                        fromfile='a/10_scripts/operating_report.py', tofile='b/10_scripts/operating_report.py'))
    (HERE / 'human-front-r17.patch').write_text(diff, encoding='utf-8')
    spec = importlib.util.spec_from_file_location('pinned_old_operating_report', old_path)
    baseline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(baseline)
    sealed_md = (HERE / 'preimage/04_reports/0001.md').read_text()
    publication = next(line for line in sealed_md.splitlines() if line.startswith('- Google 知识发布链：'))
    with patch.object(baseline, '_publication_status_line', return_value=publication):
        reconstructed = baseline.render_markdown(report)
    (evidence / 'baseline-reconstructed.md').write_text(reconstructed, encoding='utf-8')
    files = {}
    for path in sorted(HERE.rglob('*')):
        if path.is_file() and '__pycache__' not in path.parts and path.name not in ('VERIFICATION.json', 'MANIFEST.json'):
            data = path.read_bytes()
            files[str(path.relative_to(HERE))] = {'sha256': sha(data), 'bytes': len(data)}
    verification = {
        'authority': 'CANDIDATE_BUILDER_NOT_FINAL_ACCEPTOR',
        'verified_at': datetime.now(timezone.utc).isoformat(),
        'test_count': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'skipped': len(result.skipped), 'builder_tests_pass': result.wasSuccessful(),
        'legacy_tests_reused': 17, 'new_tests': 21,
        'render_input': 'preimage/04_reports/0001.json', 'render_input_sha256': sha(raw),
        'report_id': report['report_id'], 'revision': report['revision'],
        'source_identity': report['source_identity'], 'as_of': report['as_of'],
        'sealed_markdown_sha256': sha(sealed_md.encode()),
        'baseline_reconstruction_matches_sealed': reconstructed == sealed_md,
        'baseline_reconstruction_note': 'Publication line reused verbatim from original sealed Markdown, not live verification; all remaining bytes rendered by pinned baseline.',
        'rendered_characters': len(rendered), 'rendered_bytes': len(rendered.encode()),
        'rendered_sha256': sha(rendered.encode()), 'render_limit': 3900,
        'input_unchanged': report == before,
        'runtime_changed_paths': ['10_scripts/operating_report.py'],
        'unchanged_modules': ['reporting_snapshot.py', 'reporting_dimensions.py'],
        'no_generation_delivery_or_api_called': True,
        'gaps': ['G2_ADOPTION_AND_HELDOUT_AFTER_EFFECT_JOIN', 'PROGRAM_FIELD_FACT_CLOCK',
                 'ACTUAL_SUCCESSOR_RECEIPT', 'JEV_VALUE_AND_DENOMINATOR', 'ACTUAL_BILLED_MODEL_COST',
                 'OWNER_ACTION_PURPOSE_LEDGER', 'KNOWLEDGE_EXPECTED_CLOUD_MAC_COVERAGE_JOIN',
                 'FORMAL_ACCEPTED_AT_JOIN'],
        'scope': 'Only owner first-screen rendering. Seven dimensions, collectors, metrics, seal/correction/delivery schedules and authority unchanged.',
    }
    (evidence / 'VERIFICATION.json').write_text(json.dumps(verification, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (evidence / 'MANIFEST.json').write_text(json.dumps(files, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(verification, ensure_ascii=False, indent=2))
    return 0 if result.wasSuccessful() and len(rendered) <= 3900 else 1


if __name__ == '__main__':
    raise SystemExit(main())
