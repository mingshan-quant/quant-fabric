"""Freeze this local review record; not a canonical acceptance writer."""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path

HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
test=HERE/'audit-tests-20260914T013348969777Z.json'
assert json.loads(test.read_text())['all_audit_assertions_passed']
rows=[]
for path in sorted(HERE.rglob('*')):
    if not path.is_file() or 'test-runtime' in path.parts or '__pycache__' in path.parts or path.name=='REVIEW-RECEIPT.json':continue
    rows.append({'path':str(path.relative_to(HERE)),'sha256':sha(path),'bytes':path.stat().st_size})
value={'schema':'scoped-independent-code-review/v1','mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
       'record':'QF-20260914-ECONOMIC-PIPELINE-CLOSURE-R1','at':datetime.now(timezone.utc).isoformat(),
       'status':'REVIEW_COMPLETE_WITH_ACTIONABLE_FINDINGS_NOT_FORMAL_ACCEPTANCE',
       'independence':'Reviewer did not implement the Hermes c66b9105 formatter delta; no global independence assertion.',
       'production_edits':0,'real_sends':0,'budget_writes':0,'acceptance_writes':0,'economic_executions':0,
       'narrow_supported_conclusions':['Hermes claimed deployed and preimage hashes verified.',
          'Aggregation AST unchanged; current six displayed amounts independently correct.',
          'Exact net/cost/delta reconciliation from sealed rational totals; original equations residual zero.',
          'Rev2 generated/stored, not sent through the captured reserved lane; full channel receipt and human read unknown.',
          'Counterexamples prove current-render historical-readiness and decimal-boundary defects.'],
       'findings':[{'id':'REPORT-ARRIVAL-CLAIM','action':'append scoped withdrawal/correction; preserve old report and receipt','owner':'Main/Epicurus'},
                   {'id':'HISTORICAL-RENDER-READINESS','line':'10_scripts/operating_report.py:275','owner':'Main/Epicurus'},
                   {'id':'EXACT-DISPLAY-ROUNDING','line':'10_scripts/reporting_dimensions.py:406','owner':'separate formatter Builder; reviewer not implementing'},
                   {'id':'SAME-SOURCE-SCOPE','action':'same cashflow/window, not identical snapshot'}],
       'test_receipt':test.name,'test_receipt_sha256':sha(test),'audit_assertions':13,
       'review':'REVIEW.md','artifacts':rows,'next_consumer':'Main same-Mission integration; no live or canonical writes by this reviewer'}
path=HERE/'REVIEW-RECEIPT.json'
with path.open('x') as f:json.dump(value,f,ensure_ascii=True,indent=2)
print(json.dumps({'path':str(path),'sha256':sha(path),'test_sha256':sha(test)},ensure_ascii=False))
