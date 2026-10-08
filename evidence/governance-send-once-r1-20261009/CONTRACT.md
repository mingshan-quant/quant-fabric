# Current governance once candidate, r1 — HELD

This is the same Cloud engineering task, not a new Provider session, grant,
budget, ledger, signer, scheduler or automatic recovery. Main alone registers
the actual new Owner approval and verifies its applicability. Cloud made zero
Provider/model calls and did not read credentials or dispatch Worker work.

## Decisive fee qualification

The official price page was read fresh: deepseek-flash maps to V4.1-Flash;
peak input cache miss is CNY2/M tokens, output CNY8/M tokens. Owner's fixed cap
is CNY1.60. Conservatively using 1048576 input tokens and 8192 output tokens
including reasoning gives **CNY2.162688**, which does not fit.

Offpeak would give CNY1.081344, but the page does not establish whether a request
crossing a tariff boundary is priced at start, completion or per segment. A
local 420-second kill is not evidence of server cancellation. This implementation
therefore NEVER sends a Provider request: --execute persists HELD and returns 2
before importing Hermes, dotenv, SDK configuration or credentials. The final-wire
guard independently refuses the same bound even if a caller bypasses the entry.
No qualification string, byte cap, hypothetical 65k input, Owner signature or
balance can override that actual code guard.

Official HF model revision 2cba9e42aa026125f3ed06c6d98c1db82f7ca027 contains a
15.3kB chat template and standalone prompt-format reference. They establish a
model formatting reference, not API billing equivalence for the complete installed
Hermes wire. Exact tokenizer endpoints were not accessible through the web tool;
list-models and news260910 reads timed out. Those are read errors, not a finding
that files do not exist or an export/permission rejection. No model weights or
large tokenizer closure were downloaded. No exact token count is claimed.

The minimal remaining qualification is a proved peak billing input bound for the
EXACT final wire (including all system/soul messages and template/control tokens),
paired with the already bounded 8192 output total. At peak this requires input
tokens <=767232. A matching small tokenizer alone still requires API template/
hidden-overhead applicability. No approximate character count/demo is accepted.
Implement and independently qualify such an adapter in a successor; this r1 has
no caller-supplied token-count override or dynamic executable tokenizer hook.

## Fixed entry / runtime closure

Three adjacent files are required, with manifest hashes:
native_governance_once.py, offpeak_send_once.py, outbound_budget_20261005.py.
The last file exactly reuses the old final-wire guard from Main commit
3450ee1d7211e929a682fc96ac7281a8babc966f. The original native probe is referenced
by SHA in SOURCE_INDEX, not overwritten. HTTPX0.28.1 and installed native Hermes
0.21.5 are observations of the old runtime, not fresh production qualification.

Fixed directory (must be new, operator-owned 0700 and physical):
/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/offpeak-owner-0745

Main's actual preserved venv entry, never its resolved dependency-free base:

    <qualified-native-venv-python> -I -B <absolute>/native_governance_once.py --execute --directory <fixed-directory>

Expected terminal: exit2 and execution-held.json, sdk_initialized=false,
actual_outbound_requests=0. Repeating the entry fails O_EXCL and leaves the first
terminal. This is not a model attempt or an incurred fee.

Optional operator-only --inspect-request reuses the original native startup:
guard installs BEFORE native imports and credential loading, then blocks at
final HTTPX wire. It records only request hashes/size/caps/route, not request body,
keys or environment. Inspection may create a native session and encounter SDK
startup side effects; it is NOT executed by Cloud and is not qualified here.
No fake agent/Provider was run. Main must separately qualify the actual installed
sources, runtime/configuration/approval and inspection applicability before use.
The entry preserves original errors and writes an exclusive terminal in finally.

## Actual operator inputs and authority boundary

Inspection needs private fixed-directory HERMES_GOVERNANCE_REQUEST.md and
qualification.json. Qualification schema is main_governance_qualification_20261009_v1:
authorization_scope=CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY, currency=CNY,
provider=deepseek, model=deepseek-flash, owner_cap_micro_cny=1600000,
available_micro_cny>=1600000, maximum_physical_api=8, concurrency=1,
auto_retry=false, auto_recovery=0, expires_utc=2026-10-10T00:00:00+00:00,
main_verdict=VERIFIED_APPLICABLE_EXISTING_OWNER_APPROVAL_CNY_ACCOUNT_RUNTIME.
Each authorization/cny_account/runtime/resource_binding is {path,sha256} pointing
to a single-link private physical file under the real Root, rechecked at wire.
Authorization SHA is fixed to the supplied Owner original:
6633f38e0ba4a05961d5f1b5836e2a65e87791755830f60a885577fa1c6b6f4c.

This is Main's trusted applicability attestation with retained originals, NOT
cryptographic verification, a new machine grant, a substitute for the existing
approval/Root/Registry consumer, or permission to sign this target's future
acceptance. The real account GET/user/balance 200/CNY/balance>=1.60 is supplied
Main evidence and not independently fetched by Cloud. Originals themselves
have not been supplied locally; no synthetic qualification is delivered as real.

## Reusable protections and remaining tests

The final-wire guard validates official exact route/model, user marker, tool-free
messages, one output <=8192, no auxiliary outputs, timeout<=420, private source
pins and fixed 08:00–08:30BJT window (latest start08:23). It retains the original
fixed _SharedTransport guard and requires final HTTPTransport retries=0. Async,
auxiliary and second physical sends are blocked. Actual SDK retry-zero is NOT
qualified; old <=3 is not zero. No live execute branch is offered in this r1.

If a future separately qualified bound opens that branch, reservation is fsynced
O_EXCL before physical send and cannot be refilled in another process. It is an
execution reservation only, not an economic ledger. Partial/fsync failure stays
unknown and does not refund. Current production code cannot reach send because
the peak fee bound exceeds the cap. Tests temporarily reduce that constant ONLY
inside synthetic doubles to exercise the dormant replay/reservation primitive;
those tests are not evidence of real accepted fee qualification or successful API.

Provider reason must independently be stop and actual SDK completed=true,
failed=false, with an exact known normal reason. length/incomplete/max_iterations
do not qualify. Usage observations never infer charged amount; unknown stays
null. Even an eventual complete output is not itself a governance JSON decision,
effective resource, Root/Registry receipt or formal acceptance. Those consumers
remain Main/Hermes responsibility. Existing failures/fees/resources stay intact.

## Rules and validation

SOP2.19 was actually read this turn from the existing Drive original, 52295 bytes,
SHA dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9.
No SOP正文 export in this package. Routing metadata is NOT_EXPOSED, not inferred
from the Sol/High request. Candidate is engineering_custody_only and inactive.

Run from this extracted bundle, no broader discovery:

    python -B -m unittest discover -s tests -p test_send_once.py -v

Only 12 bounded synthetic tests; no installed SDK, Provider, balance API, Worker,
production modification, research001/002 or deployment. Financial scope remains
the actual limited Owner decision allowance, not general research permission.
