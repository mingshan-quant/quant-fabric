# CNY1.60 fee feasibility: reproducible HELD

Original task/branch continues. This packet is offline analysis and counterexamples,
not a send successor, SDK inspection, business session, resource, ledger or grant.
Existing R6 dispatch bytes and all consumption/UNKNOWN records remain unchanged.
No Provider request or tokenizer acquisition was attempted.

## Exact result

Original Owner source remains SHA256
`6633f38e0ba4a05961d5f1b5836e2a65e87791755830f60a885577fa1c6b6f4c`:
CNY1.60, one business session, at most eight physical requests, concurrency one,
zero retries, expires 2026-10-10 08:00 BJT. Eight is a maximum, not eight required
calls. The existing once-only profile remains one physical send. CNY2.17 is not
approved. Actual monetary charges are not estimated or reset by this analysis.

Fresh official documentation defines model capacity as input plus output, and
the Flash example specifies 1048576 total tokens. Thus the original independent
rectangle `2*1048576 + 8*8192 = 2162688` micro-CNY can be tightened to:

    maximize 2*I + 8*O
    subject to I+O <= 1048576, O <= 8192
    = 2*(1048576-8192) + 8*8192
    = 2146304 micro-CNY = CNY2.146304

This removes CNY0.016384 of conservative overreservation. It does NOT close the
CNY1.60 gap. Even O<=1 leaves a generic peak bound CNY2.097158. No output-only
choice from1 through8192 can do so. The capacity is a generic upper bound, not
the actual input count or an expected bill for the small governance request.

For one send with8192 output, an authenticated final input upper bound <=767232
tokens is sufficient at peak cache-miss prices: exactly CNY1.60. 767233 would be
CNY1.600002 and must refuse. This inverse inequality is not proof that this
request meets it. For eight sends the corresponding per-send sufficient bound
would be67232; this packet neither schedules them nor grants a retry.

## Why compact messages / local context settings do not yet prove it

The official Chat Completions schema defines `max_tokens` as output only. It
does not list `max_input_tokens` or a request `context_window` field. The model
metadata `context_window` is a capacity declaration, not a writable request cap.
The fixed R6 final-wire validator correctly refuses invented input-cap fields.
Reducing output is a real supported constraint; pretending that it limits input
or reasoning mode changes the model's input window is not.

The actual0.21.5 source identities were matched to R6's installed review:
run_agent244da863, agent_initce93f1d5, chat_completion_helpers5231a0e6.
`agent_init._resolve_context_length` stores local context/compressor metadata;
it does not establish a DeepSeek server input-token cap. The actual chat builder
passes model/messages/output caps and other settings through transport. This is
source inspection only, not SDK construction, loading or a new final-wire capture.
The existing final-wire allowlist remains the last authority on submitted fields.

Byte size, character ratios, body JSON size and local compression estimates are
not a proved input count. Prior byte-BPE proof remains conditional on the actual
tokenizer/normalizer/postprocessor plus complete API template. Those model/API
bindings are still unavailable. The denied HF tokenizer was not fetched through
another route. The public demo ZIP is not treated as a matching V4.1 certificate.
No documented DeepSeek pre-send exact-count/input-cap endpoint was found in the
reviewed API pages; this is a bounded documentation finding, not an assertion
that no internal capability exists.

Responses documents `truncation` and `context_management` as unsupported;
Anthropic documents thinking `budget_tokens` as ignored. Neither is a qualified
alternative to this fixed Chat Completions route. No route is changed or probed.
Cache hits are not guaranteed. Timeout/local kill is not proof of server billing
termination. Peak pricing therefore remains the appropriate time-independent
reservation basis; old offpeak engineering windows are not renewed.

## Applicable follow-on under the SAME approval

This is not a request for more budget. A legitimately supplied matching token
pipeline/API-rendering proof or a documented enforceable final input cap could
close the gap under1.60. Required binding: exact final physical wire and all
system/user text; model/version; complete applicable template and added special
tokens; tokenizer transformations/ids; authenticated input upper bound; output
cap8192; physical sends1; current peak prices. A count of only the user prompt,
an old inspect body or a self-declared number cannot fill that binding. Any SDK
execution would still need existing actual runtime/financial/resource and send
qualification, original session/consumption exclusivity and final-wire rechecks.
Future technical acceptance does not by itself allocate money or sign a grant.

Construction/review does not require a future own signature. The missing proof
is required before spending, not before preparing this packet. No favorable
future proof or Owner amendment is prefilled. R6's correct HELD remains in force.

## Reproduction / custody

    python -B tests/test_fee_feasibility.py
    python -I -B runtime/fee_feasibility.py --offline-report

15 targeted tests pass on Cloud Python3.12.14. The second command intentionally
returns2 with HELD, never0 masquerading as execution. It reads only this packet's
fixed original Owner fixture and pure pinned approval parser. No SDK imports,
network, private state directory, session reservation or accounting writes.
Repeated analysis does not consume, release, refund or replace any old record.
Unknown prior fees remain UNKNOWN. The report's computed narrow-input scenarios
are explicitly hypothetical and cannot authorize sending.

R6 actual review at Main commitce83dea7 is received:11 isolated construction
cases plus28 negative controls; limited GO only, no run_conversation/send/session
qualification. Correct index path is
`evidence/factory-recovery-20261009/r6-installed-review/EVIDENCE_INDEX.json`.
Initial supplied directory returned native404; bounded exact-commit tree lookup
located it. No permission refusal was retried or bypassed.

## Primary sources checked 2026-10-09

- https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ — peak Flash2/8 CNY per million cache-miss input/output.
- https://api-docs.deepseek.com/api/list-models/ — joint input/output capacity and1048576 Flash example.
- https://api-docs.deepseek.com/api/create-chat-completion/ — generated output cap; current request fields.
- https://api-docs.deepseek.com/quick_start/token_usage/ — character ratios are approximate; usage is model-dependent.
- https://api-docs.deepseek.com/guides/responses_api/ — unsupported truncation/context_management.
- https://api-docs.deepseek.com/guides/anthropic_api/ — ignored thinking budget_tokens.

No full page body, private governance wire, credentials or SDK session contents
are exported. Source excerpts in fixtures are the two pure original R6 wire
functions, used only for counterexamples. Catalogue/cost frozen packages are not
edited. Main remains sole onsite integrator; financial/formal/runtime acceptance
and production adoption are not claimed. Actual model routing: NOT_EXPOSED.
