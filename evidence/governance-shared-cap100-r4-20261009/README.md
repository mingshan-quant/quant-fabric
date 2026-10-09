# Shared cap100 capture/forward successor R4

Candidate only. Same original Cloud task/branch, same complete-task registration
and same private state. No Provider, SDK business session, production, signature,
grant, dispatch, queue, Worker, merge or deployment was performed by this work.

## Fixed inputs and actual fault

Main input commit d8398bb9080fe688004c92dd7518ebdfc13b02e3 was actually read.
Its non-secret source files are copied exactly under inputs/. Private reasoning
and raw Provider body remain exclusively on Hub. repair02 raw 13112B SHA
32c1005d0548bcd5d1899219870e3d2c98319f3233ec5a72fd15e9c2f108801c
was captured before HTTPX representation decoding. The already independent
recovery binds decoded 18382B SHA
14f11653ad52b3f14cd444a9c47a57166d7521e30c51ae60f46454356c6eb241
and final 6945B SHA
ea64ea49aa5852b01dc0060fc75b2431a8aafacb1e3ff40639bdc36cfb783b01.
The absent old Content-Encoding header remains absent. Original exit2, failed
observation, two physical requests, UNKNOWN billing and risk4.390912 remain.

R3 frozen payload6cba2701b14159bdae29c21518d94d6e03f49490 and metadata
a62208faa4956f73646ea95b67854a835588f480 are unchanged. Owner source
96e2f567e331aeaf83fc66bc0be9603a8677e54b4655a0a10a13872bc337ddb2
and SOP2.19 dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9
remain the actual read sources. Actual model routing is NOT_EXPOSED.

## Capture contract

Keep the original compressed bytes in provider-response.private, O_EXCL/fsync,
and separately pin safe representation metadata. Only Content-Encoding,
Content-Type and Content-Length are retained; cookies/auth/other headers are
excluded. Duplicate, oversized or control-character headers fail closed.
Only identity, gzip and a single br coding are supported. Brotli uses installed
brotlicffi's C streaming API with <=64KiB output buffers and exact input
consumption; gzip uses bounded zlib output. Both reject truncation, tail bytes
and decoded expansion above2MiB. Raw capture is capped at2MiB and preserved
on failure. This is a bounded guard, not a claim that arbitrary SSE overhead
fits2MiB: ALL newly admitted native requests explicitly use the supported
0.21.5 per-session nonstream selector and independently require stream=false
at the final physical boundary. No shared display/provider configuration changes.
JSON requires observed HTTP EOF; SSE requires an entire final DONE frame.
Only exact model/single choice/recognized terminal values qualify. Length/filter
may close a remote request but never produce business success. Business success
also requires independent SDK complete/not-failed and exact final-content SHA.
Usage is not an invoice and no charge is inferred as0.

## Zero-Provider recovery of the existing response

Use the same STATE (never initialize a replacement ledger):

    STATE=/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009
    PYTHON=<Main-qualified-existing-0.21.5-venv-python>
    RUNTIME=<this-fixed-delivery>/runtime
    "$PYTHON" -I -B "$RUNTIME/ledger_recovery.py" --reconcile --directory "$STATE" \
      --stage governance-repair-02 --legacy-review-file <private-copy-of-INDEPENDENT_CONCLUSION.json> \
      --legacy-review-sha256 ab4738d4820c7f18938b538b0b4cb9aa0691883c93fb3a2668d9df3ea49c9643

The review file must be a private, single-link regular file immediately in STATE.
The actual raw, old observation, original terminal and physical reservation stay
in STATE/governance-repair-02/. No invented response header is written. Only this
exact already reviewed raw/decoded/final triple enables legacy inferred Brotli.
New captures use recorded headers and ordinary --reconcile --stage <exact-stage>.
The same journal lock is held while originals are re-derived and linked to the
old physical body/registration and local-close row. PROVIDER_RECOVERED is appended
once. Repeat evidence returns the same row without append; changed evidence
rejects. No old terminal/file is overwritten. No reservation, cost, consumed
stage or original UNKNOWN charge is removed. The first governance remote flight
stays UNKNOWN. This protocol recovery is not formal business acceptance.

## Original native entry accepts a new explicitly qualified stage

The complete-task100 ceiling is bounded by real available resources; it is not
a consumption target. No further same-answer governance retry is implemented.
The existing names cost-after-research and successor-reception can use the same
native entry for their necessary tool-free model contribution, after the original
governing consumer actually validates applicable stage/resource qualification.
This runner cannot dispatch research/economics or substitute for those consumers.

Main supplies a private pinned qf_explicit_next_stage_financial_v1 record (exact
shape in ADOPTION_CONTRACT.json), actual stage request and qualification. It
binds the SAME registration, Owner, complete-task/receiver and journal head;
stage request, existing applicable qualification/resource originals; <=2 possible
remote requests including old UNKNOWN; local concurrency1, one new physical send,
zero automatic retry, and explicit finite timeout<=420. The new qualification
uses the existing exact native qualification fields, scope
QUALIFIED_COMPLETE_TASK_NEXT_STAGE_ONLY. Request/binding are exactly
STATE/<stage>.request.md and STATE/<stage>.qualification.json. New create-only
attempt directory is STATE/<stage>; no reuse, fallback, arbitrary argv or task ID.

    "$PYTHON" -I -B "$RUNTIME/native_governance_shared.py" --preflight-stage \
      --directory "$STATE" --stage-record-file <record.json> --stage-record-sha256 <actual-sha>
    # Only Main's legally qualified consumer may later choose --execute-stage
    # with exactly these two pinned record arguments. No automatic execution.

Preflight creates no session/directory/reservation. Execution atomically CAS-checks
the exact journal head, reserves before constructor and creates attempt O_EXCL.
Raw qualification/resource references are custody, NOT cryptographic verification
of a grant. Main's existing original governance/Registry consumer must validate
their applicability before recording VERIFIED_APPLICABLE_OWNER_SOURCE_CNY_RUNTIME_RESOURCE;
Cloud cannot manufacture this verdict or sign it. No future review signature is
required to construct or test this candidate.

Default new-stage output8192 has the retained conservative peak rectangle upper
2.162688CNY. A smaller stage timeout (for example model300 from Main's faithful
conditional binding) narrows supported per-process timeout environment and SDK
client/rebuild, final wire and local duration, without editing production config.
Explicit conflicting provider/model timeouts reject even when masked by smaller
values. Local time limits do not prove server cancellation.

All busy stages block new admission. Closed UNKNOWN remote flights remain counted;
two UNKNOWN flights block a third until original terminal evidence genuinely
recovers one. One remaining UNKNOWN plus a new explicitly qualified request may
be admitted within risk/cap/current balance. The physical boundary rechecks
qualification/resource pins and fresh balance. Successful/length/filter terminal
closes the new process, permanently consumes its stage, and retains its full risk.
Later qualified successor stage can therefore proceed without a permanent total
two-request ceiling. Another UNKNOWN occupies the second possible-remote slot.
No stage-reset, refund, auto retry or unlimited queue is provided.

The ledger-only --preflight-next-stage/--reserve-next-stage seam is available to
existing resource-qualified consumers; it performs no SDK/Provider action and
is a financial reservation only. The native --preflight-stage/--execute-stage
route additionally binds the exact request/runtime qualification/final wire.

## Verification and still untested real dependencies

30 targeted tests passed in Cloud CPython3.12.14 (0.343s), no network/model/SDK.
They exercise native Brotli C streaming ABI through local preinstalled CFFI/system
libraries, not Hub's installed brotlicffi object identity. Header/framing/body
drift, compressed tails/truncation/bombs, original capture on exception, recovery
replay and same-risk forward stages are covered. The original native CLI's actual
preflight ABI was invoked with synthetic pinned state and SDK was never imported.
Standalone -I recovery help was checked; its first SystemExit0 handling bug and
exit2 output remain in test-results, followed by the corrected exit0.

Main must independently verify the fixed closure against the actually loaded
0.21.5 SDK/brotlicffi C ABI, current balance, immutable existing journal and exact
private originals; perform zero-network representation/timeout qualification;
and supply actual applicable stage/resource decision via the original governing
consumer. No private raw body was fetched/exported or actual Hub journal mutated
by Cloud. Production replay, new paid call and formal acceptance: NOT_RUN.

Primary reference: HTTPX documents automatic response representation decoding
and raw-vs-decoded stream semantics at https://www.python-httpx.org/quickstart/ .
The native Brotli streaming output/input API is defined at
https://github.com/google/brotli/blob/master/c/include/brotli/decode.h .
