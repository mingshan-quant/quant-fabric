"""Freeze this local read-only branch only; no staging or publication."""
import ast
import hashlib
import json
from pathlib import Path

H = Path(__file__).resolve().parent


def read(name):
    return json.loads((H/name).read_bytes())


def main():
    audit = read('analysis-r2.json')
    tests = read('tests-r2.json')
    coverage = read('coverage-and-capability.json')
    proposal = read('proposed-cap.json')
    assert tests['passed'] and tests['tests'] == 8
    assert coverage['original_quality_only'] is True
    assert len(coverage['negative_quality_fixtures']) == 2
    assert proposal['ready_to_activate'] is False and proposal['allocation_active'] is False
    control = read('matched-1h-control-69.json')
    cohort = read('cohort-69.json')
    assert cohort['selected_count'] == 69
    assert control['cohort_sha256'] == cohort['cohort_sha256']
    files = []
    for path in sorted(H.iterdir()):
        if not path.is_file() or path.name == 'DELIVERY.json':
            continue
        raw = path.read_bytes()
        if path.suffix == '.py':
            ast.parse(raw)
        files.append({'path': str(path), 'relative_path': path.name, 'bytes': len(raw),
                      'sha256': hashlib.sha256(raw).hexdigest()})
    delivery = {
        'schema': 'bounded_economic_audit_delivery_v1',
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'scope': 'QF-20260914-ECONOMIC-PIPELINE-CLOSURE-R1',
        'status': 'READ_ONLY_AUDIT_AND_BUDGET_INDEPENDENT_PREP_COMPLETE',
        'fact_cutoff': audit['fact_cutoff'], 'main_report': 'ECONOMIC-FINDINGS.md',
        'authoritative_analysis': 'analysis-r2.json', 'proposal': 'proposed-cap.json',
        'grant_issued': False, 'allocation_active': False, 'ready_to_activate': False,
        'consumer': 'Main integration and Aquinas authority audit; Owner budget decision and Hermes governance if required',
        'economic_evidence_increment': 0, 'model_calls': 0,
        'hub_writes': 0, 'worker_writes': 0, 'dispatches': 0,
        'grant_signature_reads': 0, 'protected_oos_payload_reads': 0,
        'independent_acceptance_claimed': False,
        'tests': {'focused': 8, 'pass': 8, 'quality_only_original_73': True,
                  'alternate_horizon_fail_closed_fixtures': 2, 'scripts_ast_valid': True},
        'new_preparation': {
            'frozen_coverage_cohort': 'cohort-69.json',
            'matched_existing_1h_control': 'matched-1h-control-69.json',
            'actual_raw_hashes_and_core_quality': 'coverage-and-capability.json',
            'matched_corrected_base_net_display': control['cases']['base']['corrected']['totals']['net']['display_decimal_36_digits'],
            'engine_calculate_called': False},
        'technical_gaps': proposal['technical_gaps'],
        'authority_gap': 'Only enabled W118 balance is consumed; no unspent standing allocation established. Proposal is not permission.',
        'history_notes': [
            'tests.json preserves failed 36-versus-32 aggregation-count expectation; tests-r2.json corrects fixture without relaxing equations',
            'analysis.json preserves preflight count issue; analysis-r2.json joins non-economic result semantics and excludes three engineering successes',
            'metadata/usage observations are not provider billing or unobserved runtime model identity',
            'Grant files were statted from references only, not opened; guarded SSH identity verified before read probes'
        ],
        'manifest_files': files}
    raw = (json.dumps(delivery, ensure_ascii=False, indent=2)+'\n').encode()
    with (H/'DELIVERY.json').open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'file': str(H/'DELIVERY.json'), 'sha256': hashlib.sha256(raw).hexdigest(),
                      'files': len(files), 'status': delivery['status']}))


if __name__ == '__main__':
    main()
