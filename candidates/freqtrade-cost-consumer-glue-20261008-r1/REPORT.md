# Cost Consumer Glue R1

Status: OFFLINE CANDIDATE, NOT independently qualified or deployed.
Financial/formal research acceptance remains HELD. No engine, task, API/SDK,
provider, network, installer, economic grant, signature, Root or production
configuration action was performed. No VERSION bump or author commit.

## Exact Inputs And Preservation

Base: `cd344e5174198f401ff07f39bcf323b9f97d1135` (actual148).
The shared checkout advanced to `c06d9ec249a62ecf6ebc08355189ead9b4e19b9f`
during this work; unrelated Main changes were not reverted.

Cloud interface was read from exact commit
`6c1b3b29ce346a3104ed2055e8e96bf75ebcce1b`.
Cashflow/native original bytes were compared against local Git payload
`0f3473fd8298f89b07673d53e430206b3dc18280`;
metadata `9aa7710594bebbd9775509b04bcb7f37074573be`,
whole manifest `65071139d3b2c8f5a4efda93a5a52d8749f16f3660fdca6eb84acc637829f86e`.
No remote fetch or API call. Exact copies in fixtures/ are test/package inputs,
not modified Cloud source and not a newly installed provider.

Frozen R4 core remains
`340ca68310e91d8c1ce08e2178b371d6229c8fb1d4106be64d0cee6567afdc98`.
Old cashflow bd4d... and native contract 765e... are unchanged.
No process_scope, health, API, core maintenance, Cloud branch or source changed.

## Four Implemented Seams

1. Summary dispatch: explicit top-level 2026.9, cashflow-v2 selector or native-v3
   selector selects the new branch. Malformed new requests cannot fall through
   legacy arithmetic. Valid new requests require require_trade_cashflows=True,
   the original exact Cloud cashflow contract and native_execution_contract.
   No fee, stress, market, stake, grant or resource defaults are invented.
   Client _extract_backtest_metrics accepts keyword-only observed_cost_runtime
   produced by bind_runtime, attaches the exact original Cloud v2 report.
   Legacy requests still use the unmodified old calculator.

2. Source capsule v2: capture_loaded_runtime(CaptureContext) only observes
   an already-running native CLI; it NEVER imports/starts Freqtrade. It checks
   actual sys.executable/sys.prefix, loaded package version/origin, actual cwd,
   three loaded module origins and all four actual source-file hashes, including
   the bot source. The bot need not be imported by a backtest CLI. Source commit
   is explicitly a fixed-source-pin inference, not a measured Git HEAD or task
   value. The D candidate path is fixed from the actual148 packaged original
   install receipt b2709d...; it is not taken from task paths or profile004.
   This is trusted-process observation, NOT an OS sandbox or hostile-interpreter
   attestation. The caller supplies authenticated same-command context.
   CaptureContext is available before future artifact/receipt hashes exist.

   make_versioned_cost_capsule retains the entire original native ZIP, metadata,
   embedded strategy inside that ZIP, bounded unchanged v1 runtime audit,
   same-task observation, four source originals, original new request, original
   summary and exact claim/generation/package/worker/workspace/window binding.
   The new request must already be canonical JSON bytes; otherwise it is
   rejected, never silently rewritten. No such rule is applied to old requests.
   Exact 11-member inventory, duplicate/path/symlink checks and bounded reads
   apply. New schema cannot be interpreted as v1 or vice versa.

3. Paired recomputation: Worker _consume_versioned_cost_originals and Hub can
   call the SAME artifact.recompute_versioned_cost_capsule/pure recompute_v2.
   They consume a SourceAuthority independently obtained from authenticated
   custody, NEVER from task parameters or capsule self-declaration. A stored
   receipt must have a real string file_id, exact byte size and SHA; queued,
   skipped_duplicate and duplicate_local cannot confirm custody.
   Parent/Hub must also verify receipt ownership for this original task and
   claim in its existing authenticated chain. This module provides no API or
   authentication bypass and a self-created Python dataclass/ACK is not trust.

   Native-v3 is invoked on original stats/metadata/strategy with actual bound
   runtime identity and original summary/window. All eight checks must MATCH
   and cashflow must be VALID/valid=True/complete=True. Every returned overall
   consumption result remains financial_status=HELD, formal_acceptance=False
   and runtime_authorization=False, including MATCH. Native-v2 stays facts-only.
   Existing estimated fee fields are not upgraded into new financial authority;
   the exact v2 report is the new finite cost evidence.

4. Recovery: recover_versioned_cost_capsule and the new client consumption
   method retain original schema, task, claim, worker generation/source/package,
   workspace, archive basename/hash, request, summary, observation and execution
   window. There is no substitution of the recovery worker's current generation,
   reinterpretation as legacy C workspace, new execution or retry.
   Existing recovery entry points and old result/audit formats are unchanged.

## Actual Missing Prerequisites

This is a functional pure consumer/capture-hook candidate, NOT a complete newly
activated native CLI route. The current legacy launcher has no reviewed
same-CLI source recorder. _run_structured_backtest therefore intercepts explicit
new requests BEFORE its legacy preparation/engine path and returns UNKNOWN,
engine_started=False, preflight_blocked=True and exact missing_inputs.

No genuine same-task 2026.9 CLI ZIP, original metadata/summary, loaded-source
observation and authenticated source receipt were supplied as applicable cost
inputs in this task. The successful engineering004 profile is not substituted.
This does NOT claim those inputs cannot exist elsewhere.

The minimum remaining producer integration is to call capture_loaded_runtime
inside the actual CLI process in its D task workspace, persist its bounded raw
output/source originals alongside that command, then bind the actual completed
command window and original summary. Parent captures full native originals,
builds v2 capsule, uses the EXISTING upload_evidence(task_id,path,evidence_type),
and only after authenticating stored/file_id/SHA/size calls the shared consumer.
No new upload bus, scheduler, economic rerun or task-param authority is added.
The new client pure original-consumption entry is not itself exposed as a
task-dispatch branch. Actual Hub authenticated-custody wiring is a later
integration of this same fixed code, not a second implementation.

The 40MiB total/expanded capsule bound (32MiB inner native ZIP) is a parser bound,
NOT an observed upload success/capacity or resource allocation. Real originals
and measured custody are prerequisites for actual consumption, not for building
or independently reviewing this source. Technical, runtime, recovery, economic
slot and formal adoption decisions remain separate.

## Packaging And Review

Package these candidate Main bytes: qf_freqtrade_cost_consumer.py, changed
local_worker_client.py and qf_native_execution_artifact.py.
Add the TWO EXACT original Cloud files, separately from the legacy module:
- runtime/worker/freqtrade-cost-v2/qf_native_cashflow_v2.py
- runtime/worker/freqtrade-cost-v2/qf_native_execution_contract.py

The loader verifies both SHA values on each call plus legacy arithmetic SHA.
It uses a private native-v3 module alias, does not replace the legacy native
module, and rejects preoccupied/foreign cashflow module identity. Cloud files
are unchanged; both Worker and Hub need the identical packaged code and
legacy dependencies. No docs/tests are runtime-executed as delivery members.
Package changes, live request enablement and review acceptance are NOT done here.

Repository write set: exactly four files listed in FREEZE.json (two modified,
new pure module, new test). Client delta: 20 additions/4 deletions; artifact:
17 additive lines with every old function AST unchanged. No formatter.

Candidate reconstruction: base commit + candidate/tracked.patch for the two
existing files, then candidate/qf_freqtrade_cost_consumer.py to runtime/worker/
and candidate/test_freqtrade_cost_consumer.py to tests/. Verify all four full
SHA256 values in FREEZE.json. Copies and baseline retain preimages without
duplicating the large client or any database.

28 isolated tests passed on Python 3.13.3 in 1.035s; git diff --check passed.
Only synthetic contract/claim/ACK fixtures are positive examples, never live
qualification. Tests cover exact Worker/Hub/recovery equality, Cloud arithmetic,
old client metric behavior, all untouched client methods/old artifact AST,
missing/altered member and source pins, claim/gen/workspace substitutions,
receipt negative cases, original summary/native mismatch, namespace/provider
drift, real fixed source-pin bytes from148 ZIP, capture hook and no-engine
early return. Neither the 107 R4 tests nor any engine/Windows task was rerun.

Run from repo:
```sh
python3 -B tests/test_freqtrade_cost_consumer.py --fixtures '/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007/cost-consumer-glue-r1/fixtures' --worker-package '/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007/local-worker-client_windows_v1.1.23.148.zip' --preimages '/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007/cost-consumer-glue-r1/preimages'
```

All exact input/output file hashes, original package/receipt identity and
reproduction paths are in FREEZE.json; full test output is tests.log.
