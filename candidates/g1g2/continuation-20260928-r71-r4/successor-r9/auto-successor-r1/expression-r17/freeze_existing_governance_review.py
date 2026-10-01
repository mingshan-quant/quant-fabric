"""Small frozen input package for genuine Hermes, not a governance decision."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'existing-execution-governance-review'

def ref(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('bounded_physical_ref')
    raw = path.read_bytes()
    return dict(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))

draft = json.loads((OUT / 'DRAFT_DISPOSITION.json').read_bytes())
paths = [HERE / 'prepare_existing_program_review.py', Path(__file__).resolve(),
    OUT / 'DRAFT_DISPOSITION.json',
    HERE / 'existing-execution-cashflow-recovery/receipt.json',
    HERE / 'existing-execution-cashflow-recovery/post_execution_arithmetic_witness.json.gz',
    HERE / 'existing-execution-cashflow-recovery/INDEPENDENT_CASHFLOW_REVIEW.md',
    HERE / 'existing-execution-cashflow-recovery/independent_decimal_review.py',
    ROOT / draft['program_ref']['path'],
    ROOT / draft['covered_trials'][0]['evidence']['path'],
    ROOT / '10_scripts/research_program_review.py',
    ROOT / '10_scripts/qf_research_cashflow.py']
receipt = json.loads((HERE / 'existing-execution-cashflow-recovery/receipt.json').read_bytes())
paths.append(ROOT / receipt['original_source_capsule']['path'])
manifest = dict(schema_version='existing_execution_failure_governance_inputs_v1',
    manifest_id='g1g2-ascent-20260926-existing-execution-4240-processing-bound-review',
    generated_at=datetime.now(timezone.utc).isoformat(),
    mission='CODEX-QUANT-ROOT-ASCENT-20260909',
    scope='Independent exported development arithmetic and exact retained failure settlement; not original frozen trial conformance, independent OOS, promotion or new allocation.',
    formal_original_economic_acceptance=False, frozen_contract_changed=False,
    new_economic_attempts=0, new_model_proposal_calls=0,
    required_original_consumer='research_program_review.reviewed_termination',
    files=[ref(path) for path in paths])
path = OUT / 'manifest.json'
with path.open('xb') as stream:
    stream.write((json.dumps(manifest, sort_keys=True, indent=2) + '\n').encode())
print(json.dumps(dict(manifest=ref(path), file_count=len(paths), decision=False)))
