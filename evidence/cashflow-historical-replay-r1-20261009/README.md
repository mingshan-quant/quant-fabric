# Historical cashflow v1 identity replay R1

Same original Cloud task/branch, candidate only. No Provider, native engine,
live database, market data copy, Worker, economic trial, production, signature,
grant, merge or deployment. The prior fee R4 and publication R2 are unchanged.

## Received actual counterexample and confirmed source identities

Main/Faraday reported a current authenticated throttle12 parent replay failing
native_execution_custody:producer_report_not_reproduced. Old cashflow1.0.1 and
current1.0.2 differ only in implementation_version and canonical_sha256;
all trades/transactions/totals are equal and current arithmetic is VALID/complete.
Original old canonical9dbbff83e7db4d89622a24b1e21366cc1a7f538843c333625f350c558a67c5b9
and currente3ba0f95e8cf6c397925e7b50959a8701eda4820cc0406a6c8f3e4df954d3451,
242 native trades, native-33.38512509/slippage-55.38112419/stress-77.37712329
are Main observations, NOT newly executed/proved economic results in Cloud.
Actual capsule/report stay onsite; no private DB/market data was fetched.

Git exact4a4037bd310cd00898d0d199a2f4e237102431a2 runtime cashflow
bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b
and native contract765ea4a24297f2337ecc8178439c94ebc8369621c785eeaefa1264f73dfee673
match the supplied fresh Hub source pins. They are the TWO replacement baselines.
That Git branch's custody060e706.../artifactdbd26f89... include later cost-route
work; they are different from the supplied installed legacy artifact8651304...
and cached legacy custody4c3ef320.... These differing sources are kept distinct
in SOURCE_INDEX.json. The latter legacy helpers are included ONLY as isolated
test dependencies; do not install/copy them over the actual accepted helpers.

## Minimal change

runtime/qf_research_cashflow.py adds replay_historical_cashflow_report(current,
reported). runtime/qf_native_execution_contract.py invokes it only for a
cross-version summary witness. It admits exactly current1.0.2 → historical1.0.1
under cashflow_evidence_v1. Both reports must be VALID, valid=True, complete=True,
errors=[], and independently canonical-hash self-consistent. It projects only
implementation_version to1.0.1, recalculates the old canonical hash, then requires
the entire canonical report to equal the old report. EVERY economic/source/input/
contract/count/trade/transaction/total field remains exact; bool/int aliases and
new fields cannot pass. No monetary tolerance or arbitrary version fallback.

This is a proof against CURRENT complete arithmetic of the exact historical
identity. It does not claim to execute a missing old1.0.1 engine, recreate an
old trial, upgrade an exposed sample, alter cost semantics, or authenticate a
producer. Identity metadata/hash are reconstructed and verified, not ignored.
The old report/params/source bytes are never changed. Current1.0.2 builder
output/default/no-summary path remains byte-for-byte equivalent to original.
Failed/invalid/incomplete or genuinely differing legacy reports remain held.

The native contract uses the verified old identity for its existing cashflow
result binding. Therefore the unchanged native artifact and custody can compare
the entire original native report exactly. In particular custody's
require(value == reported.get('report'), 'producer_report_not_reproduced')
is NOT removed or weakened. All existing source SHA, claim/generation/runtime,
receipt sequence, time window and capsule guards continue to run.

## Entry / source qualification

No new CLI, daemon, selector, economic allocation or queue. The original
native_execution_result_custody.recompute_received(...) still calls the accepted
qf_native_execution_artifact.recompute_native_execution(...) and
qf_native_execution_contract.check_execution(...). Bind only the two runtime
candidate files through the applicable existing loader/qualification mechanism.
Main must update the exact affected source pins and obtain applicable independent
acceptance; old Source24/40 signatures are NOT silently reused for these new bytes.
Future own signature/receipt is not a compilation/test prerequisite.

Example zero-paid replay after Main independently qualifies the candidate sources:
use the SAME authenticated task/claim/result/evidence/capsule, params and command
window in the original custody/program_runtime interface. Do not rewrite historical
trade_cashflow_evidence, native_execution_conformance.report, canonical receipts
or latest registry pointer to make them agree. Record both original old report SHA
and current build SHA and the new source identity outside the frozen report.

## Verification / limits

    python -I -B delivery/tests/test_historical_replay.py

15 tests passed0.149s/CloudCPython3.12.14. Pure stdlib arithmetic and synthetic
capsules/canonical-index rows only, no actual SQL authority or live data. The
historical1.0.1 test witness is explicitly a synthetic projection, NOT an original
old engine or a real accepted receipt. Tests prove old comparison fails and new
exact proof passes, preservation of current/no-summary behavior, and old hash/
schema/version/trade/transaction/totals/fee/input/source/claim mutation rejection.
The full unmodified legacy capsule/custody functions are invoked, not copied
comparison logic. Actual Main/Faraday 242-trade replay is still NOT_RUN in Cloud.

Remaining: Main actual source loading/pins including installed custody identity;
independent technical review; original live program_runtime readonly replay;
applicable source qualification/acceptance and resource registration. Those do
not require a new Provider call for this engineering proof. All economic/Root/
Registry/adoption decisions stay with the original governing consumer.

Rules actualSOP2.19SHA dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9.
Owner100shared source96e2f567e331aeaf83fc66bc0be9603a8677e54b4655a0a10a13872bc337ddb2
is unchanged; this task makes no new expense, refund or resource/grant. Actual
Cloud model routing NOT_EXPOSED; requestedgpt-6.1-sol/high is not actual routing.
