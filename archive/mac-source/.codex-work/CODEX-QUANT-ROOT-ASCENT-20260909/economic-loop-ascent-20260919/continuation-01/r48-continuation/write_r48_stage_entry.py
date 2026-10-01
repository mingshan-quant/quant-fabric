"""Generate an additive evidence entry from actual closing readback."""
import hashlib
import json
import sys
from pathlib import Path
W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import stage_files
facts=json.loads((W/'r48-delta-closing-readback.json').read_bytes())
identity=facts['identity']['value']
statuses=[x['status'] for x in facts['registry']['deliveries']]
signed=[{k:x[k] for k in ('path','sha256')} for x in facts['signed_artifacts']]
verdicts=[{k:x[k] for k in ('path','sha256')} for n,x in facts['independent_artifacts'].items() if n=='verdict.json']
text=f'''# R48 Additive Stage Entry

Mission: CODEX-QUANT-ROOT-ASCENT-20260909 / economic-loop-ascent-20260919 / C01.
Fact cutoff: {facts['at']}. Builder: OpenAI Codex, session model gpt-6-astra / ultra.
This is a partial Mission delivery, not profitable-system certification. The original time target has been exceeded; no completion percentage is invented.

## Actual Economic And Autonomous Operation

Three actual R10 development executions are retained: one frozen-sample-equivalent rerun and two changed development variants, all negative. Independent positive increment is 0; no new independent mechanism/OOS/live profit is claimed. Baseline-slippage results are -26.31287784, -35.43045533 and -40.31049904 USDT. Native and stress results, fee/funding decomposition and raw references remain in [the earlier stage entry](STAGE_RETURN.md), not compared across mismatched cost scopes.

The existing observer naturally allocated child04 after child03 rejection, received its actual Worker132 economic result, consumed it at 2026-09-20T23:35:32Z and allocated child05. Codex did not enqueue those successors. Child05 completed a model call and abstained; it did not run another backtest. Total current requests: {len(facts['requests'])}. No old settlement was refunded.

The finite parent remains bounded at six children, twelve model requests, six economic runs, 14,400 reserved Worker seconds, concurrency one, expiry 2026-09-26T20:41:29.012197Z. Reserved child slots at cutoff: {len(facts['allocations'])}. Raw unused parent counters are not automatically refundable or spendable old child reservations. This is not indefinite refill authority.

## Same-Contract Corrections

Worker rejected a null inactive execution contract although the authenticated model had explicitly abstained. The Hub now records a narrowly proven planning disposition while preserving the original failed decision and charges. Actual completion, request/canonical/claim/input/runtime binding and exact schema-error scope are required; the pure classifier alone authenticates nothing. Unknown/malformed/auth/network failures do not become successful research.

Independent review then found a real mismatch between the current child allocation authority and retained material authority. The failed frozen target was preserved. Two successor-binding lines now carry the resolver-verified new material authority consistently; the parent envelope and old request authority remain separate and unchanged. Ten regression cases passed on Mac and isolated Hub with real authority/material context, wrong-authority/hash/window counterexamples, v1 compatibility and replay reading a real persisted second request after time advanced. Existing seven production requests were reconstructed unchanged before/after deployment.

Recovery restored the actual previous two modules in isolation and re-exercised those seven readers and preserved abstention behavior. It was not a production rollback. Later new successor reservations require compatible readers until reconciliation; history cannot be deleted to simplify rollback.

## Independent Scope And Consumption

New manifest SHA256: `{identity['manifest_sha256']}`.
New identity: `{identity['delivery_identity']}`.
Manifest: [abstention-authority-frozen/delivery-manifest.json](abstention-authority-frozen/delivery-manifest.json).
Actual registry statuses at cutoff: `{json.dumps(statuses)}`.
Independent verdict references: `{json.dumps(verdicts)}`.
Actual signed references: `{json.dumps(signed)}`.

These references, not Builder self-tests or CLI exit, establish any accepted scope. Previous successor acceptance remains separately valid. Unfinished previous review sessions, failed target and independent diagnostics remain auditable. Whole Mission, profit, model source-absence claims, unmet disk target and future natural cycles are excluded.

The newest native Acceptor session ended without a verdict, signature or acceptance consumption. It disclosed that it executed file-based probes after its inline execution was denied. The native message receipt is preserved in [native-acceptance-boundary-receipt.json](native-acceptance-boundary-receipt.json); those probes are NOT adopted as qualified independent acceptance. The stopped session is not resumed and no approval is simulated. Remaining P2 behavioral review and any formal signing require a compliant native permission path. This new delta cannot borrow the preceding acceptance. Ordinary source tests and publication continue without altering permissions.

## Current Wait And Governing Interpretation

Current supply: `{facts['supply']['value']['status']}`. Worker `{facts['worker']['worker_version']}` heartbeat: `{facts['worker']['timestamp']}`; current task: `{facts['worker']['current_task']}`. Health or idleness is not sustained economic productivity.

Model reopening reasons remain unverified priors. A file-only Hermes operating receipt was actually received; it is neither a grant nor engineering acceptance. Missing precomputed columns do not prove existing OHLCV transforms impossible. Its suggestion to require a genuinely new source for every reopening is NOT adopted as a new hard gate: a changed falsifiable research question on existing data may be lawful development/calibration without becoming new independent-source evidence. Actual availability, useful question selection and durable automatic adoption of a next research action remain unproved. No production material revision or new experiment was manufactured for these corrective tests.

The real persistent observer continues consuming supply state without blind retries; no extra scheduler or Mac 30-minute loop was created. Its existence does not prove that a source-adjudication obligation has a running consumer. The highest remaining economic constraint is producing and adopting a worthwhile, nonduplicate next question, not treating three negative tests as global family exhaustion.

## Capacity, Reports And Knowledge

Same-filesystem baseline U0=33,682,391,040 bytes on /dev/vda3 at 2026-09-20T18:22:05Z. Initial cleanup net reduction was 4,577,873,920 bytes (13.59%), below 20%; do not treat that old value as the final batch measurement. The authoritative post-publication measurement is [final-capacity-sample.json](final-capacity-sample.json), including retained cold archives, new evidence and concurrent growth. The earlier stage's closing-readback pointer is not itself a disk measurement.

Current runtime, unique evidence, authority/canonical lineage and minimum local recovery were retained. Further safe deletion sufficient for 20% is unproved. Restoration manifests and consumer checks are in [capacity/delivery.json](capacity/delivery.json). No core recovery depends on an offline Worker.

The actual September21 daily sealed at 06:00:02 BJT and transport completed at 06:06:08, 68 seconds later than the unchanged 06:05 schedule; Owner reading is unknown. It was not resent or rewritten. Later reporting changes have functional replay evidence, not yet a subsequent natural daily.

The existing human Google document, machine handoff publisher and Mac Obsidian mirror have separate publication/readback receipts under `economic-truth`. The latest incremental receipt, not a source-file write alone, proves the relevant destination. No new knowledge system was created.

## Complete Evidence Entry

Hub base: `/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/r48-continuation/`.

- [Fresh closing readback](r48-delta-closing-readback.json): actual registry, signed files, runtime pins, service and Worker facts, parent, old decision and natural disposition.
- [Deployment](abstention-authority-deployment/receipt.json), [isolated functional restore](abstention-authority-deployment/restore-verification/receipt.json), [Hub regression](abstention-authority-rehearsal/receipt.json).
- [Independent review directory](abstention-authority-independent/) and [preserved earlier accepted scope](successor-independent-completion/verdict.json).
- [File-only operating interpretation](abstention-file-governance/decision.json), explicitly nonbinding where narrower than Owner authority.
- [Final same-filesystem measurement](final-capacity-sample.json) and the latest separate source/Google/Mac publication receipts under `economic-truth/incremental-publication/`.

No new Owner research-budget decision is requested. Ordinary same-contract work remains authorized, but the new delta's independent acceptance is blocked at the native execution-permission boundary and unfinished P2 proof. A real native permission covering the applicable isolated review must precede any new protected attempt; it cannot be replaced by Builder self-signing or repackaging the refused command. Old sessions remain stopped. This is not an unbounded budget, trade authorization or whole-Mission completion.
'''
path=W/'R48_STAGE_ADDENDUM.md'
raw=text.encode()
if path.exists():
 assert path.read_bytes()==raw
else:
 with path.open('xb') as f:f.write(raw)
print(json.dumps(stage_files([path])))
print(json.dumps({'path':str(path),'sha256':hashlib.sha256(raw).hexdigest()}))
