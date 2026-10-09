# Shared cap100 r2: terminal/startup repair only

Same complete_task_id `QF-GOVERNANCE-ONE-COST-AFTER-RESEARCH-SUCCESSOR-20261009`, receiver t_6d3eba11, existing Main state budget100-20261009, same new Owner10973B/SHA96e2f567e331aeaf83fc66bc0be9603a8677e54b4655a0a10a13872bc337ddb2. Original R1 remains unchanged at081442755bf2245a5667e77f76cd035b2861e76a; metadata ce2595566c47cac3353be9bd45e3284b1ce6e845. No task/cap/registration/stage/risk reset.

The original input/CLI/authority contract is unchanged:
https://github.com/aba415319ming/quant-fabric/blob/ce2595566c47cac3353be9bd45e3284b1ce6e845/evidence/governance-shared-cap100-r1-20261009/README.md
The six runtime files here form a complete pinned successor; task_authority.py, sdk_once_policy.py and outbound_budget_20261005.py are unchanged. Same 0.21.5 installed source/timeout profile, actual whole-wire gate, one initial governance constructor/send. This R2 does not implement a repair retry or a new SSE size limit; those newly reported requirements are subsequent bounded work. No R1 governance replay is permitted by this delivery.

## Separate the three states

- Runtime busy: only while local SDK is active/unconfirmed. `local_sdk_closed` is required; a partial constructor/failed close remains busy. It is a local SDK observation, not whole-machine/process-tree or server-cancel proof.
- Consumed stage: never removed, even when no request was sent. Same governance stage cannot be re-created or refunded.
- Expense: all SESSION/PHYSICAL upper reservations remain accumulated, actual charge UNKNOWN. Runtime completion never changes risk or credits the cap.

A complete JSON HTTP response with a recognized stop/length/content_filter/tool-call terminal, or a complete SSE terminal event plus a separately framed [DONE], is a completed Provider request. Full HTTP validation/auth/balance/rate rejections also terminate the request. 408/gateway/5xx, malformed/missing frames and interrupted prefixes stay UNKNOWN. All preserve the full risk. Stop + SDKcompleted/!failed/exact normal reason + complete captured native JSON are still required for `GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE`; length/filter/rejection never become business success, accepted authority or a grant. The original native/Hermes consumer must separately validate the actual decision.

OpenAI stops SSE consumption at [DONE] before necessarily requesting HTTP EOF. R2 records `protocol_response_complete` separately from `http_response_complete`; the end marker must be a complete, separate event, not text inside another data frame. Provider observation is re-derived from the original private response and compared with the stored metadata, including raw SHA/bytes. No SDK completed flag alone establishes Provider terminality.

## Unknown flight isolation

`Ledger.terminal(stage,'UNKNOWN',local_sdk_closed=True)` with an existing PHYSICAL writes QUARANTINE. It clears local runtime busy, keeps stage consumed, preserves all upper risk, and reports `unknown_provider_stages`. It explicitly does NOT assert Provider stopped or bill settled.

Default next `reserve_session(...,provider_required=True)` remains blocked by unknown Provider flight under the current one-Provider-concurrency contract. An independently lawful, zero-Provider stage may explicitly use `provider_required=False`; it consumes the stage and reserves the same conservative upper against the same cap. Its `physical()` gate always refuses. This is a financial/local-progress seam, not research/grant authorization or an automatic dispatcher. Main must establish that the work is genuinely independent and uses no API/auxiliary/fallback. Runtime unknown/partial journal still blocks even that seam. No quarantine deletion, automatic retry, refund or new state path exists.

R1 OPEN/SESSION/PHYSICAL/TERMINAL rows remain supported; absent provider_required means True. A R2 QUARANTINE row is intentionally rejected by the old R1 reader as an unknown row kind; do not downgrade to R1 to bypass uncertainty. The R2 reader never edits existing rows.

## Startup evidence and adoption

Guard install, imports/source pins and SDK setup are inside the bounded stdout/stderr/exception collection. Failure before SDK construction with zero PHYSICAL records closes local runtime HELD and persists an actual terminal artifact; it keeps governance consumed and risk. A constructor which started but did not return, failed close, partial journal or unavailable local proof remains HELD/UNKNOWN. Initial start-artifact failure before run_native likewise closes only a proven no-PHYSICAL reservation. First exception type and secondary cleanup errors remain separate. Files are exclusive/fsynced; failed/partial originals are not overwritten.

For an already-running R1, Main waits for the actual parent/supervisor terminal first. A successful R2 source qualification does not retrofit HTTP EOF, session closure or a Provider stop into R1 originals. Main may call the trusted Ledger.terminal seam only from real, same-run evidence of local process/SDK completion; with unknown Provider flight use UNKNOWN and retain risk. This is a recovery observation, not a second constructor or signed governance decision. Existing incomplete R1 captures remain original; newly reported response_bound prefix is not a Provider terminal or token-limit violation.

## Verification

`python -B tests/test_terminal_r2.py` runs26 focused tests. state_fixture.py contains only synthetic setup derived from R1, with test-only Owner pin substitution and fake SDK modules/credential. No actual AIAgent, Provider, production state or network is used. Covers complete JSON/SSE length/filter, stop controls, complete request rejection, missing EOF/end frame, malformed frames, unknown quarantine, independent nonProvider progression and physical refusal, startup/source failures, partial constructor/close, primary preservation, stage/replay/cost invariants and actual CLI pre-SDK failure collection. The old28-test/SDK qualification is referenced, not rerun as this new scope.

Main reports R1 first actual session175827_ba1b66, one PHYSICAL, response2MiB-bound failure, local process exited, remote/billing UNKNOWN,2.162688 reserved. Cloud has not read its private original body or confirmed an independent onsite result. This is an actual Main report, separate from synthetic evidence. Current R2 still has the inherited2MiB transport capture cap; a subsequent streaming repair is needed before another qualified governance attempt. Owner100 source permits bounded repair attempts in the same complete task; this release's initial once-stage gate is not a claim that Owner permanently prohibited all repair attempts.

Cloud Provider0/real SDK0/production0. Main owns actual qualification, recovery application and original native decision/resource consumers. SOP2.19 original52295B/SHA dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9; repo2.16 is historical. Actual model routing NOT_EXPOSED. No financial acceptance, reset, signature, grant, merge or deployment is asserted here.
