# Factory Cost Node R2 Independent Review

Verdict: QUALIFIED_LIMITED_SOURCE_SCOPE. No reproducible defect found in this
specified result-node repair and compatibility surface. Reviewer did not
implement either R2 source/test file. This is independent engineering evidence,
not Hermes/Root signature, Registry consumption, deployment or economic adoption.

## Fixed Identity

- Author FREEZE.json SHA256: 24a8ddbff0a3009b285a2999385ba508c5d047cea5a60e4da4921c5a4f61385d.
- Source native_cost_result_custody.py SHA256:
  54b2791c6881e991fb4fb8a347f4878a58ee7ce5fed205e7c1d323567ede16e1, 18603B.
- Test test_native_cost_result_custody.py SHA256:
  48fb0b1a5290b1fc3d33deb9c937b561100c56db952ab50d546eadf17d019fdf, 23734B.

All author frozen artifacts, before/preimages/final and original red/green logs
matched their byte counts and SHA. Current shared source/test match final exactly.
The frozen delta changes authenticated() only by one result-node require; removing
it yields identical complete source AST. The old-v1 body is unchanged. Supporting
shared inputs are exact preserved R1/R2 snapshots, not current Worker/Harness or
an unreviewed Cloud branch. R1 original finding/log/driver/result remain unchanged.

## Deterministic Replays

- Original R2 test bytes against before source: 15 methods, 16 failures, 0 errors;
  every failure is the expected ValueError-not-raised node inconsistency. These
  are actual red reproductions, not failed tests relabelled passing evidence.
- Same exact R2 tests against final source: 15 methods PASS, exit0.
- Independent suite: 15 methods PASS, exit0; retains eight independently authored
  R1 checks (excluding its old gap-as-accepted assertion), four R2 independent
  methods and three newly authored narrow checks.
- 20 node-negative subcases: separate attestation.node_id and lineage.node_id,
  success/partial, OTHER_NODE/null/empty/false plus true. Each valid baseline
  actually recomputes; only the node field changes, canonical row/claim local-01,
  envelope/details and all other rows remain fixed. Rejection is
  native_execution_custody:versioned_result_node; database bytes do not change.
- Eight absent/present-correct combinations pass, preserving omission compatibility
  without defaulting present null/empty/bool to absence. Present fields must equal
  the canonical local-01 row, which is already tied to claim.target_node.
- Result row or claim target changing from local-01 rejects, including a newly
  rehashed envelope. All receipt-only node, unique role/order/window, historical
  generation/package, original inbox, source-authority and summary checks retained.

Independent observations and complete raw replays are recorded in
independent-results.json, focused-replay-commands.json, commands.json and the
corresponding stdout/stderr files. All copied code/fixtures and writes are confined
to this review directory; no implementation or original evidence was edited.

## Result Is Not Upload Identity

Result compatibility needs no stored_as/evidence_id/content_sha256/size_bytes
upload fields. Even present forged upload-only metadata does not change a valid
result: receipt_identity is called twice, exclusively for evidence_upload rows.
Replacing the result-envelope artifact_id or lineage.result_id with stored_as
rejects; wrong envelope SHA also rejects. Canonical result selector, lineage ID
and Hub-computed envelope remain distinct from stored filenames/receipt labels.

## Actual Shared Cost Recompute

Positive flow invokes real settle_produced once and real recompute_v2 twice via
wraps, never a fabricated successful return. Historical original .151 package
and manifest plus the original .148 Freqtrade fixture are consumed. Providers are
the exact preserved shared/Cloud arithmetic bytes, with no Cloud source edit.
Full cashflow/report and source authority are retained in independent-results.json.

Synthetic fixture totals reproduced: open100, close110, price PnL10, fees0.21,
funding0, reconstructed native net9.79 (reconciliation delta0), slippage0.105,
net-after-slippage9.685, stress-net9.528. These are real function calculations on
synthetic original-source fixtures, NOT real profits or a fresh native engine run.
Replay returns identical results and leaves the canonical fixture DB unchanged.
Financial HELD; formal_acceptance/runtime_authorization/economic_promotion false.

## Preparation Failure Preserved

The first red/green launch in isolated copies ran zero tests: fixture git-show
resolved relative to the copy rather than its original repository. Both raw
errors are retained in red-replay/green-replay stdout/stderr, not claimed as node
defects. replay-focused.py corrects only this review's historical-read routing to
the same fixed local git-show argv at the actual original repository. Test/source
bytes are unchanged. No network Git command or successful cost-call mock is used.
Final red-focused and green-focused outputs are the qualified replays.

## Limits And Handoff

Source-only qualification. No full-library test discovery, current Worker source
or 46-test Worker requalification, SSH/network/QQ/model, real database read/copy,
Cloud source write, financial production write, signature, Registry or deployment.
The prior 24-pin/32-loader/36-union deployment boundary is reused, not newly
qualified. Main owns integration and any subsequent original governance/acceptance.

input-pins.json and postcheck/freeze bind unchanged originals and review inputs.
The local audit guard denies out-of-directory writes and network effects; it is
test isolation, not an OS sandbox or universal hostile-process proof. Git access
is only the fixed historical local baseline read. No author code was repaired.
