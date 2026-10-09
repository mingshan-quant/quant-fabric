# Same-approval final-wire custody r3, execution remains HELD

Same Cloud task/branch and Owner source, not another approval or replenished ticket.
Original r1/r2 and private signature successor remain immutable. Main's source
commit b62d1d86cdd63b70e4ffef3ad41fed0c588a14af was actually read. Its
evidence/factory-governance-20261009/OWNER_LIMITED_GOVERNANCE_APPROVAL.json is
1247B, SHA256 6633f38e0ba4a05961d5f1b5836e2a65e87791755830f60a885577fa1c6b6f4c.
Owner approval was recorded 2026-10-09 07:45:34 BJT; expiry is 2026-10-10 08:00
BJT. CNY1.60 existing-balance approval is conditional on actual fee hard enforcement,
one session, <=8 physical requests, concurrency1, no auto-retry/renewal. This
candidate retains its narrower physical-send maximum1. It creates no grant/signature.

The old 08:00-08:30 engineering/offpeak window has passed; that does NOT mean
Owner approval expired. The new clock check uses the original approval interval
and makes no discount-timing assumption. No local timeout is treated as server-side
cancellation. Full-context PEAK bound remains CNY2.162688 > CNY1.60, so --execute
still durably returns HELD/exit2 BEFORE SDK, config, credentials or Provider.
Removing the stale engineering clock does not open the sender. Actual charge
unknown stays null, not zero or refundable. Old state/receipts remain unchanged.

## Complete wire inspection original

Only the existing fixed inspection route changes. At final HTTPX _send_single_request,
after final POST/HTTPS/provider route and source-pin rechecks, inspection writes
the actual complete request body, <=131072 bytes, as final-wire.raw.json. It writes
original bytes, not JSON reserialization, truncated messages, message hash or
decoded character estimate. No Authorization headers, environment/config/keys,
URL credentials or remote body export are included. This LOCAL PRIVATE body can
contain the actual SDK's system/context/governance contents and must stay private;
review/redaction and applicable permission are required for any later export.

The body and final-wire-identity.json are O_EXCL, mode0600, file+directory fsynced,
in the SAME fixed state directory:

    /opt/quant-fabric/04_reports/governance-receiving-20261009-r1/offpeak-owner-0745

The historical directory name is retained; it is not a current offpeak claim.
New Git custody namespace is solely an engineering source version, never a new
runtime state path or approval. Existing inspection/execution/reservation records
are not deleted/reset/retried. If an existing one-shot record blocks the entry,
preserve it; no alias or new directory is an allowed recovery route. Partial
publish/fsync failures leave originals and unknown state intact.

Capture precedes compact-message validation, so a real SDK's unsupported field,
history or injected system context can be diagnosed without a physical send.
That capture is not profile acceptance or a token bound. Wrong route, oversized
body, expired approval or source drift is refused before the body artifact.
The guard still refuses before physical transport, with no automatic resend.
The inherited send guard/source, SDK zero-retry policy and byte-BPE proof module
stay byte-identical to r2. Only offpeak_send_once.py and the native entry's exact
adjacent guard pin change; the full five-file closure is supplied.

Same fixed native ABI, only after Main's original runtime/config/source qualification:

    <qualified-native-venv-python> -I -B <absolute>/native_governance_once.py --inspect-request --directory /opt/quant-fabric/04_reports/governance-receiving-20261009-r1/offpeak-owner-0745

This can initialize native SDK/session and its side effects; Cloud did NOT execute
it. It is not proof of installed SDK qualification or an authorized paid probe.
Existing qualification refs and ordinary onsite protections still apply. Main
owns actual invocation and result consumption; no future target receipt is needed
to build/analyze this candidate. No Worker/Root/Registry/queue/config was changed.

## Honest remaining fee dependency

No actual Hermes final wire was captured in Cloud: tests used real HTTPX0.28.1
serialization with synthetic payloads and forbidden transport count0. Need the
qualified installed native wire and legitimately supplied model-specific complete
tokenizer/config/template plus API rendering correspondence to apply the r2
mechanical bound. Mathematical byte-BPE proof on synthetic configuration does not
authenticate DeepSeek V4.1 Flash or prove complete server/API rendering. No
input-byte count is relabeled a billable input-token count.

HF403 remains STOPPED: no retry, alternate route/Actor, model download or paid call.
Main's account-readback says CNY balance covers1.60, with model_calls0; that is
not a proved fee bound. The owner expiry remains separate from missing qualification.
Original r2 independent 12 policy/12 boundary scope remains HELD; it is not replaced
by the new tests or upgraded to Provider acceptance.

## Fixed tests and evidence

From this delivery root:

    python -B -m unittest discover -s tests -p 'test_*.py' -v

11 passed (9 affected interval/capture/actual adjacent-entry tests +2 original real
HTTPX tests). Native entry's actual --execute verified the new adjacent closure and
returned HELD without importing SDK. No installed AIAgent or Provider was run.
Original r2 14 tests/SDK AST fixtures were not rerun or recopied. The new tests
have all required imports/dependencies in this small delivery.

Also received the Main NATIVE003_SOURCE_INDEX.json projection (12514B) at the
same commit, binding Worker156 package4449d997 and private003 claim/sequence6515
to pre-query signature rejection/evidence5e7d1056. It confirms no query process
and no model call in that projection; actual WinVerifyTrust codes remain unknown.
Private diagnosis was already delivered at payload94774aa/meta aa850343; this
fee successor does not edit or deploy those files.

SOP2.19 original read in this same task:52295B,
SHA256 dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9.
Actual Cloud routing NOT_EXPOSED. Main MODEL_ACTUAL refers to its separate thread,
not this Cloud routing. Engineering custody only; financial branch remains HELD.
