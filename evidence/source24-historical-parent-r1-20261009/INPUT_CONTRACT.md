# Historical parent selection source contract v1

The existing authorized NEW policy binds a descriptor using
`historical_parent_selection = {path,sha256[,bytes]}`. Paths are canonical relative
repo-independent Hub Root paths, never guessed prefixes. Optional bytes is
verified as an integer exact length. A program registry row's enabled/status
fields are not reference fields. No policy-SHA-in-descriptor cycle: the descriptor
binds policy_id and target_sequence; the policy binds descriptor bytes by SHA.

Exact descriptor fields (all required):

| Field | Value/source |
| --- | --- |
| schema_version | development_historical_parent_selection_v1 |
| policy_id | actual new policy ID |
| target_sequence | integer, exactly the new request sequence |
| latest_predecessor | {path,sha256[,bytes]}, actual one active program |
| parent_program | {path,sha256[,bytes]}, actual registered disabled history |
| parent_trial | actual unique trial ID |
| parent_task | {path,sha256[,bytes]}, exact trial task source |
| parent_evidence | {path,sha256[,bytes]}, exact consumed 03_evidence/inbox original |
| task_id / claim_id / evidence_id | actual canonical identities, not invented |
| claim_commit_seq / evidence_commit_seq | actual kernel integers, evidence after claim |
| semantic_lineage_sha256 | actual historical task's own semantic lineage |
| sample_class | DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS |
| experiment_kind | MECHANISM_IMPROVEMENT |
| cashflow_count | exact verified development result count |

Main's supplied intended originals (not read/accepted by Cloud as economic facts):

- Program economic-loop-btc-turnover-20260919, throttle12; reported count242.
- Program raw SHA ac8ed56fc4312ba3d9ee24613d494a66a9cb4fd5edaa20401cd4ad7f89bb9ebc.
- Semantic lineage c455219decb555dbfe274c972143c7655d1f15d7d623cd5c96a648029d3d7d11.
- Evidence path 03_evidence/inbox/2026-09-19T16-46-14_local-01_422a1d44c67b_freqtrade_min_backtest_local-01_20260919T164612Z.json.
- Evidence raw SHA dea57ab62f3648fc092c83c2e995ab0ebc18d591efe2b030823ac110a2100c69.
- Latest predecessor remains successor10-run02, parentless reviewed settlement.

The actual program/task paths and canonical claim/evidence IDs/sequences are
not supplied here and must be obtained by Main's existing readonly interfaces.
This is a precise remaining input set, not a request for market/data copies.
Existing controller authenticates producer/claim/runtime/input/cost results.
No newly invented acceptance signature or mock ledger is substituted.

Source refs, descriptor, registry and results are bounded and read-only. New
source/parent/allocation scope must be independently accepted in its phase.
Preserve any bytes member in actual new policy/scope identity; this candidate
does not rewrite old migration equality rules or adopt an old scope for a new
policy. Material/projection must be the actual selected parent's source with
unchanged frozen data/costs; a latest-program pointer substitution is forbidden.
