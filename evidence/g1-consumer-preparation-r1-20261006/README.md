The selected preparation is an offline execution-contract precheck before a
future authorized proposal/economic Worker start. It reuses the original
consumer functions and renderer, reducing the specific wasted-call risk visible
in old001's `declared_features_not_executed:basis_mean,basis_std` failure. The old
request, result, rejection, charge and resource reservation remain unchanged.
No new hypothesis/model response or evaluation of001 is produced.

`contract_precheck.py` loads the exact material R2 pure-closure helper (fixed
0ff8596873573b13319501748ca96e8eefdce1cd, SHA8fd0fb8e...) and its eight existing
source pins. The original strict_validate/_validate_dsl, source scope validation,
semantic_dsl and render_strategy_source do the work. It verifies complete source
pins before compilation, uses selected pure AST closures, does not call migration
resolve or set a runtime marker, and compiles generated strategy syntax without
executing or importing the strategy. It does not add a replacement production gate.

The job is JSON with schema quant-fabric/offline-proposal-contract-precheck/1,
`candidate` and `validator_inputs` references of exact {path,sha256}, and a list
of `prior_contracts` references. Each path is relative to the explicit isolated
data root, has no symlink/traversal fallback, and total unique bytes are bounded
by2MiB; at most128 prior contracts. Validator inputs are exactly params, manifest,
limits and feature_scope, from the real frozen template/material/policy when
used with real inputs. Source-map has the eight source roles in source-index.

Run in an isolated process with supplied original files:

```sh
python -B contract_precheck.py --data-root ISOLATED_INPUT_ROOT \
  --closure-source FIXED_R2_PREFLIGHT_SOURCE --source-map SOURCE_MAP.json --job JOB.json
```

Success is CONTRACT_VALID_LIMITED (exit0). Failure is REJECTED or
FAILED_CLOSED_PROGRAM_ERROR (exit2). It emits metadata on stdout only, including
source/input identities, execution key and generated syntax hash. No ledger,
claim, queue, Registry or output package is written. Replay reads only.

All12 selected tests use explicit synthetic contracts/template/manifest and the
actual source-pinned consumer functions. Tests cover transitive feature use,
old001 rejection shape, renamed duplicate semantics, retained threshold change,
future lag, full composed lookback, insufficient startup history, undeclared
mark columns, funding as a signal, source drift, JSON/path guards and real CLI
replay without mutation. They do not execute a strategy, SDK or economic test.

Exact executed command:

```sh
QF_MATERIAL_CLOSURE_SOURCE=/workspace/material-semantic-preflight-r2-20261006/preflight_material.py QF_PRECHECK_SOURCE_MAP=/workspace/material-semantic-preflight-r1-20261006/local-source-map.json python -B test_contract_precheck.py -v
```

For reuse change only the explicit source locations to the same pinned bytes.
No complete new genuine proposal contract/history bundle was supplied, so
real-candidate precheck is NOT_RUN. Historical prior records are syntax-checked
and mapped through the original semantic identity, not requalified with today's
policy. Supplied-record dedup does not prove complete history or the additional
current behavior_dsl/entry-feasibility/business acceptance gates. The returned
history coverage always states SUPPLIED_RECORDS_ONLY_NOT_VERIFIED_COMPLETE.

MaterialR2's actual48 OHLCV+48mark rows semantics PASS is reused, not rerun.
The archived original request declares full_member_rows9984 and not_full_history;
that descriptor is not full-history availability, fresh quality or independent
OOS proof. Exact original source/member hashes and July10–12 exposed slice are
in research-readiness.json. A future genuine check needs the frozen candidate,
actual original template params/data manifest/risk limits/scope and bounded
original observed-contract references. A future governed economic evaluation
additionally needs full pinned futures/mark/funding settlement data, unchanged
fee0.0005 and baseline slip0.0005 EACH per side (stress slip0.001 as an alternative),
and original after-cost evidence/consumer lineage. Funding is signed once;
no missing data fill, no relabelled exposed OOS, no new information assertion.

Stop before Worker dispatch on any consumer rejection; stop dedup interpretation
at missing history coverage; stop any economic/net result at absent genuine data,
funding/cost/claim custody; stop runtime admission while either gate is false or
actual applicable resources/qualification are not supplied. Receipt of this
engineering package is not financial permission or research acceptance.

BUSINESS_ENTRY.md and business-entry.json map the original governance/task
consumers and exact waiting event. Zero new Provider/Worker/001002; finance HELD,
historical fees UNKNOWN, actual routing NOT_EXPOSED. Current rules SOP2.18,
historical PR4 engineering/main rules remain distinct. Same task and branch;
no new scheduler, merge, deployment, Hub read or canonical correction.
