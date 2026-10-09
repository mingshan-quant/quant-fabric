# Current governance cost qualification r2 — partial proof, send remains HELD

Same original task and Cloud branch. r1 payload9570e382 / metadata1c402a35 remain
immutable. Provider calls0, no Worker/task/Root/Registry/approval/config/fee mutation.
Main registers the real Owner CNY1.60 approval and owns actual qualification/call.

## What is now proved, and what is not

`prove_rendered_bound(tokenizer, rendered_prompt)` validates a narrow no-normalization,
no-prefix, no-padding, no-postprocessing ByteLevel+BPE configuration with all256
byte alphabet symbols. Its proof is mechanical: UTF-8 byte -> one mapped alphabet
symbol -> one initial BPE symbol; merges only reduce count. Nonempty added tokens
consume >=1byte and emit one ID. Thus tokens <= complete rendered UTF-8 bytes.
This is NOT characters/4, HTTP request size, a tokenizer estimate or 1M-context
assumption. Unsupported tokenizer shapes, normalization, prefix insertion,
postprocessors or missing alphabet symbols fail closed rather than silently
applying this proof. Caller must first include EVERY template/special token in
the rendered prompt. An empty/plain message-only render is not a qualified API
prompt just because this mathematical function accepts it.

The underlying original implementation sources were actually read at tokenizers
v0.22.2: pre_tokenizers/byte_level.rs bytes_char()/pre_tokenize and models/bpe/model.rs
merge_word. This does NOT establish the actual V4.1 model uses that verified shape.
Source references are in SOURCE_INDEX; no generic BPE claim is substituted for
the missing model-specific configuration.

At peak, input boundB costs2*B microCNY, plus8192*8=65536 microCNY output including
reasoning. Maximum admitted input would be767232 tokens at the exact CNY1.60 cap.
For a PROVED32768-token upper bound the fee is CNY0.131072. This example is
conditional arithmetic, NOT the actual native prompt's count or fee qualification.
No discount timing/server cancellation is assumed and no usage unknown becomes0.

## Complete final-wire precondition implemented

`compact_wire(raw, strict)` requires real UTF-8 JSON<=32768B, exactly one fresh
system/user pair, all complete string contents<=16384UTF-8B, no history, images,
names, reasoning_content, hidden extra fields, prefix/FIM/auxiliary parameters,
or tools. The wire may omit tools (official no-tools default) or explicitly send
tools=[]; the diagnostic distinguishes these cases. Explicit max_tokens int<=8192,
fixed deepseek-flash/high thinking profile. This returns wire hash, body bytes
and decoded message bytes separately, NEVER a fabricated token count. Original
guard performs strict duplicate/nonfinite parsing and route/time/marker checks.

Full source-backed template rendering is STILL REQUIRED. Actual Hermes may inject
soul/system/context messages; none are excluded from the final-wire checks or
silently truncated. The compact shape can refuse an installed serialization.
Do not rewrite semantic instructions just to force it through. A faithful compact
governance request must retain receiving/task/resource/fee/expiry/no-tools and
decision-not-grant semantics plus usable original references.

## Actual SDK zero-retry compatibility repaired

Read original NousResearch/hermes-agent f97608f178d1ffeca59860195ab7da295f7c8e5f.
Actual run_agent.py SHA244da863... matches the previously fixed installation.
agent_init.py1396+, conversation_loop.py1421/1560 establish `_api_max_retries=1`
means ONE total attempt, i.e. zero app retries. Setting it0 would skip the first
attempt. client_lifecycle.py436+ builds per-request OpenAI clients max_retries=0;
agent_runtime_helpers.py1899 sets the same primary-client default. Actual native
SDK/client/source load has not been run in Cloud.

`sdk_once_policy.sources(installation)` verifies exact physical source hashes.
`apply(agent)` then narrows only the new invocation object's total attempts1,
auto-recovery0, empty fallback chain/model; requires already zero OpenAI client/
rebuild retries, no tools and no credential rotation. It does not edit production
config or keys. No monkeypatch of the SDK or constructor is used. `validate`
checks drift. Final HTTPX transport retries0 and original send-once guard still
protect summary/auxiliary attempts which app retry policy alone cannot prevent.

## Native entry and honest current terminal

Five adjacent runtime files form the complete new local wrapper closure:
native_governance_once.py, offpeak_send_once.py, outbound_budget_20261005.py,
byte_bpe_bound.py, sdk_once_policy.py. Original final-wire guard bytes unchanged.
The native entry binds its new guard hash and uses the preserved real native venv
invocation, never a resolved base interpreter with missing SDK dependencies.

    <qualified-native-venv-python> -I -B <absolute>/native_governance_once.py --execute --directory /opt/quant-fabric/04_reports/governance-receiving-20261009-r1/offpeak-owner-0745

Current expected terminal remains durable execution-held.json/exit2 BEFORE SDK
startup/credentials/Provider. No send-capability was opened by conditional byte
arithmetic. The same r1 fixed state identity, expiry and consumed/unknown records
must be preserved. Do not delete a prior HELD record or retry another directory.

Optional --inspect-request uses the original native startup and zero-retry policy,
then refuses before HTTPX physical send. Operator must separately qualify actual
installed sources/config/side-effects and original permissions. Cloud did not run
it; it is NOT a free model attempt. It may create a local native session. The
synthetic tests do not authorize that startup or sign a resource.

## Precise remaining material/qualification

Need original small tokenizer/config/format artifacts for official
deepseek-ai/DeepSeek-V4.1-Flash revision
2cba9e42aa026125f3ed06c6d98c1db82f7ca027:
- tokenizer.json (or an authenticated complete pipeline/vocab-alphabet projection;
  inspect actual size first, no model weights or unbounded copy),
- tokenizer_config.json and chat_template.jinja (existing page reports15.3kB),
- encoding/encoding.py (existing page reports37.3kB), if needed to verify template
  semantics and model/API correspondence rather than guess it.

No hash for these unreceived originals is invented. There is no future target
signature/acceptance prerequisite to analyze/build the adapter. The exact compact
native final wire is also not supplied or executed here. After the originals are
lawfully supplied, validate their actual pipeline, render ALL controlled prompt
tokens, bind the actual final wire, and only then replace r1 full-context gate in
a versioned successor with the source-backed peak reservation. Ordinary technical
acceptance still does not create financial/resource authority.

Retrieval conditions: default Shell network was EPERM; supported additional-network
read of the small HF tree returned proxy Tunnel403 Forbidden, chunk4885c5, exit1.
That rejected read was stopped, with no route/Actor bypass or model download.
No auto-review rejection is claimed. Git recursive-tree read separately returned
Transport closed; preserved without retry. Read of two guessed SDK module paths
returned404; source traversal resolved real modules and retained those errors.

Official Chat Completions schema was read fresh: it documents /chat/completions,
max_tokens, tools, output usage and finish reasons. No input-token hard-cap/count
endpoint was found in that schema/official targeted searches. This is a bounded
finding, not a global assertion that no such service can exist. The official
token-usage page offers an offline ZIP and explicitly distinguishes approximations;
the demo was not used as V4.1 billing proof. No guessed endpoint was invoked.

## Verification and rules

    python -B -m unittest discover -s tests -p 'test_*.py' -v

14 tests: UTF-8/JSON-escape separation, BPE counterexamples, exact peak boundaries,
actual pinned original retry-loop/client-constructor functions exercised via
isolated AST extraction+doubles, and REAL HTTPX0.28.1 serialization plus late
request-hook mutation. Physical transport invocation0 in both HTTPX tests.
Only the two original modules needed for those tests are in tests/originals;
their original hashes are asserted. They are NOT runtime replacement files.
No installed AIAgent/Provider was instantiated. Fixture token configs are clearly
synthetic and not model/source/acceptance originals.

SOP2.19 actual original read in the same turn:52295B,
dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9.
Actual routing NOT_EXPOSED. Engineering custody only. r1/Snapshot003 and the
Worker156 signature-failure handoff remain unchanged. WinVerifyTrust error-code
diagnosis is a separate next scope, not a prerequisite to these fee source tests.
