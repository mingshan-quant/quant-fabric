"""Build a content inventory and stage a single scoped Builder package."""
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, run, save, stage_files


def ref(p, role):
    raw = p.read_bytes()
    return {'relative_path': str(p.relative_to(B)), 'sha256': hashlib.sha256(raw).hexdigest(),
            'bytes': len(raw), 'role': role}


def main():
    dependencies = run(r'''
import base64,hashlib,json
from pathlib import Path
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
p=D/'live-preflight-20260913/report/tests/test_report_closure.py'
raw=p.read_bytes()
print(json.dumps({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'content_base64':base64.b64encode(raw).decode()}))
''')
    save('runtime/existing-test-dependency.json', dependencies)
    paths = []
    for name in ('audit-report', 'audit-economics', 'authority-candidate', 'formatter-candidate', 'frontier-candidate', 'report-candidate', 'intake', 'runtime'):
        paths.extend(p for p in (B / name).rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.name.startswith('.'))
    for name in ('intake-receipt.json', 'intake-exact-receipt.json', 'support-readback.json', 'ingress-capability.json', 'existing-acceptance-consumers.json', 'rollback_all.py', 'freeze_delivery.py'):
        paths.append(B / name)
    paths = sorted(set(paths))
    references = [ref(p, 'ORIGINAL_BUILDER_EVIDENCE_OR_REPRODUCTION') for p in paths]
    custody = {'schema': 'qf_scoped_custody_mapping_v1', 'source_root': str(B), 'hub_root': REMOTE,
               'rule': 'same relative path and bytes; absolute captured Mac paths remain historical, resolve through this mapping on Hub',
               'registered_worker_artifact': False, 'files': [r for r in references if 'SUCCESSOR-PROPOSAL-R2/' in r['relative_path']]}
    cp = save('input-custody-map.json', custody)
    paths.append(cp)
    references.append(ref(cp, 'INPUT_PREPARATION_CUSTODY_NOT_RESEARCH_PUBLICATION'))
    deployed = []
    for path, sha in (
        ('/opt/quant-fabric/10_scripts/operating_report.py', 'bc2400ddef9e4575e81c6e3eb7268ee6e69fa155a54a0502babda769204f8933'),
        ('/opt/quant-fabric/10_scripts/reporting_dimensions.py', '5cf5c20636bdaf6d310c7787d077b8544bc130477b1923eb4f7ddcb320b7f5c5'),
        ('/opt/quant-fabric/10_scripts/v81_information_gain_controller.py', '346ff2a4302d42ee8fd7602f06a513b72bdc4fc739045da35c7193b945e4293d')):
        deployed.append({'path': path, 'sha256': sha})
    facts = {'schema': 'qf_scoped_builder_delivery_facts_v1', 'task_id': 'QF-20260914-ECONOMIC-PIPELINE-CLOSURE-R1',
             'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909', 'fact_cutoff': '2026-09-14T02:15:44.759315+00:00',
             'new_economic_attempts': 0, 'new_economic_results': 0, 'new_independent_evidence': 0,
             'new_research_allocation': False, 'deployed_runtime': deployed, 'evidence_references': references,
             'engineering_scope': ['exact display rounding', 'same-report revision-specific native QQ custody and dedup',
                                   'existing observer reviewed-frontier scope', 'economic/authority audit and quality-only fixed R2 inputs'],
             'independent_acceptance': False, 'whole_mission_complete': False,
             'external_gaps': ['no unspent covering research allocation', 'new qualified Hermes review/consumption not yet proved',
                               'offline Google authorization absent; machine projection 411 stale',
                               'OpenAI safety-support diagnosis unknown; denied navigation and sixteen held items untouched',
                               'next natural 06:00/06:05 corrected report cycle not yet occurred', 'recipient reading unknown'],
             'open_findings': {'critical': 'No newly proved in deployed scope; not a system-wide audit',
                               'high': 'Economic continuation still lacks allocation; independent review pending'},
             'rollback': {'script': REMOTE + '/rollback_all.py', 'live_apply_executed': False,
                          'isolated_behavior_restore_exercised': True, 'live_preflight': 'runtime/rollback-all-preflight.json'}}
    fp = save('delivery-facts.json', facts)
    paths += [fp, B/'DELIVERY.md', B/'ACCEPTANCE.md', B/'REVIEW_AND_CORRECTION.md', B/'OWNER_DECISION.md', B/'prepare_freeze.py']
    receipt = stage_files(paths)
    save('runtime/final-stage.json', receipt)
    print(json.dumps({'staged_files': len(receipt['files']), 'bytes': sum(r['bytes'] for r in receipt['files'])}))


if __name__ == '__main__':
    main()
