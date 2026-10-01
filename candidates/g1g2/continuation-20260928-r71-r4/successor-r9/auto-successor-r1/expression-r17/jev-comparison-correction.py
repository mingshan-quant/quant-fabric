"""Append evaluation correction, never rewrite a paid request or original label."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

def main():
    here=Path(__file__).resolve().parent/'jev-engineering'
    raw=(here/'actual-result.json').read_bytes();value=json.loads(raw)
    request=json.loads((here/'request.json').read_bytes())
    correction=dict(schema_version='engineering_comparison_correction_v1',
      at_utc=datetime.now(timezone.utc).isoformat(),
      original_result_sha256=hashlib.sha256(raw).hexdigest(),
      original_request_sha256=hashlib.sha256((here/'request.json').read_bytes()).hexdigest(),
      original_baseline_preserved=True,original_raw_scoring=3,
      issue='The PIT question asks whether leakage is ALREADY PROVEN, not whether leakage actually exists. The frozen UNKNOWN label answers the latter different question.',
      question=request['questions']['pit']['instructions']['question'],
      corrected_proof_predicate_label='no',actual_leakage_state='UNKNOWN',
      observed_jev_choice=value['answers'].get('pit'),
      shared_unambiguous_cases=['transport','cached_renderer','runtime_scope'],
      shared_cases_agree=all(value['answers'].get(k)==value['baseline'][k] for k in ('transport','cached_renderer','runtime_scope')),
      corrected_four_case_alignment=4,
      comparison_strength='POST_CALL_LABEL_CORRECTION_NOT_PREREGISTERED_SUPERIORITY_OR_INDEPENDENT_ACCEPTANCE',
      adoption='Future semantic comparisons distinguish truth-of-event from existence/sufficiency-of-proof before scoring; no admission or PIT gate is weakened.',
      downstream_unseen_task_effect='PENDING',economic_evidence_delta=0,additional_paid_calls=0,
      net_token_or_cost_saving='NOT_PROVEN; additional1343input/145outputtokens and519ms are a cost, not saved compute',
      invoice_charge='UNAVAILABLE; token-derived estimate0.000056406USD is not invoice')
    out=here/'comparison-correction.json'
    if out.exists():print(out.read_text());return
    out.write_text(json.dumps(correction,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(correction,ensure_ascii=False))
if __name__=='__main__':main()
