# R6 Independent Limited Review

Verdict: **LIMITED_GO_SOURCE_DELTA_AND_INSTALLED_TIMEOUT_CONSTRUCTION**.
No blocking counterexample was found in this narrow R6 delta. This is NOT a
governance/session/send qualification, Hermes signature, Registry acceptance,
production deployment or approval to spend. The reviewer did not implement R6.
Hermes upgrade remains a candidate; no upgrade/retry/snapshot/service action was
performed by this review.

## Fixed Source

- Metadata:b0876479471b6d8ed3f5b33574d3d3f5bc15fca5
- Payload:a9757137de9a5e7c42a36beabc5666a055f1457e
- Namespace:evidence/governance-send-once-r6-20261009
- Manifest:bf141e385c1e9f6e4db6fea94d3da5e47066cbcfa2f50c80b2894ba6b73d9f7f
- sdk_once_policy.py:87ae43e7a57fba9c48ea5117324dc1644974ca3545a39ca9b3f488284c459213
- native_governance_once.py:6fd0d5306c82cbbc2027024d7f0e81316188c71c2e2f1a1c82161bbb3a875b82

All15 payload files/70832 bytes matched the fixed Git objects and manifest.
Compared with the preserved R5 closure, only RequestTimeoutBinding.narrow_client
and .validate change scalar handling; native runner only updates the adjacent
policy pin. Top-level timeout_profile/sources/apply/validate/need ASTs are equal.
approval_contract, peak_send_once and outbound_budget are byte-identical. Source
was read/copied, never repaired or rewritten by this reviewer. See
MATERIALIZATION.json and SOURCE_DELTA_RESULTS.json.

## Actual Installed Qualification Scope

The stable pointer resolved to the exact old0.21.5/f97608f physical install.
Eight runtime source pins and process_bootstrap pin matched. The prior R5 source
mount inventory was reused and2164 source-file hashes were verified, not a new
installation or dependency scan. Actual Python3.11.15, OpenAI2.24.0, HTTPX0.28.1,
httpcore1.0.9 and python-dotenv1.2.2 were used. Per-case loaded paths, dependency
hashes and versions are in original result.json files.

Eleven sequential isolated processes all exited0 in149.152 seconds total.
Eight constructed a temporary real AIAgent; two rebuilt its actual SDK client.
No case ran AIAgent.run_conversation, native run_native or --inspect-request.
Only actual OpenAI._build_request and the installed stream-timeout helper were
used to observe timeout consumption. No send, Provider response or business
session was exercised. This does not claim a newly verified final wire from an
actual conversation; unchanged prior R5 final-wire evidence remains separate.

| Case | SDK-built connect/read/write/pool | Installed stream write/read/connect | Result |
|---|---|---|---|
| Default |15/420/15/10 |420/420/30 |pass |
| Provider120, initial SDK float120 |120/120/120/120 |120/120/60 |pass |
| Provider240/model90, initial SDK float90 |90/90/90/90 |90/90/60 |pass |
| Rebuilt provider120 client |120/120/120/120 |120/120/60 |pass |
| Rebuilt model90 client |90/90/90/90 |90/90/60 |pass |

Thus both original R5 actual scalar compatibility counterexamples are resolved
within the tested construction scope. R5 original failure records remain intact.
Default shorter connect/write/pool values are preserved; they are not raised420.
The original default read=None is narrowed before request construction.

Provider600/model90 masked conflict rejects before AIAgent construction and
without environment mutation. Environment, configuration and post-binding scalar
client drift reject with their exact timeout_* errors. The policy-edges process
adds28 negative controls (bool/NaN/Inf/zero/negative/string/dict/None, both
client and rebuild drift, and masked invalid config) plus one mixed-dimensional
positive10/90/120/15. These are test values, not production configuration changes.

## Financial Rejection

The original Owner approval bytes SHA
6633f38e0ba4a05961d5f1b5836e2a65e87791755830f60a885577fa1c6b6f4c
were used unchanged. Original approval cap1600000 micro-CNY remains below the
fixed reservation2162688 micro-CNY. Exact BudgetGuard.start_execution rejected
HELD_PEAK_RESERVATION_EXCEEDS_APPROVED_CAP before creating execution-start or
business-session reservation. sent=0; SDK was not constructed in this fee case.

The account999.00 and runtime/resource/qualification objects in this ONE private
fee fixture are explicitly SYNTHETIC, not current account evidence or a real
signature. Even this ample synthetic balance cannot expand the Owner cap.
Changing only the fixture approval cap to2.17 was rejected as unbound_owner_source.
Neither AMENDED_OWNER_SHA256 nor REVIEWED_SEND_QUALIFICATION_SHA256 was changed;
both remain null. **1.60 HELD;2.17 NOT APPROVED.** No future allowance is issued.

## Isolation and Evidence

Each case used its own nonsecret HOME/state/tmp, explicit dummy credential,
read-only installed source/dependencies, network/PID/IPC namespaces and dropped
capabilities. Production Hermes HOME, ledgers, original business state and
installation.env were not mounted. HTTPX sends were unconditionally rejected by
the test harness, with a socket/DNS audit guard behind it; all observed HTTP send
attempts and network audit events were zero. No network probe was sent.
No real governance request or secret was read. The only local SDK sessions are
disposable fixture state, not the approved business-session consumption state.

Original result/log files and bwrap mount arguments were copied back with
per-file SHA256:52 files/7620552 bytes, all matched. No fixture HOME/database or
production database was copied. Boundaries:35 CPU seconds/1280MiB address space/
4MiB per output file/55 seconds wall per case, concurrency1. No rerun was needed.
The launcher has completed; no new ongoing worker is claimed.

Main may use this narrow independent technical result as evidence, not as the
missing financial/send authorization. Production use, any business session and
Provider interaction remain unperformed and unqualified by this review.
