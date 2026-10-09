# Carrier R1 independent source review

**LIMITED_GO_SOURCE_CARRIER_ONLY. No blocking defect found in the reviewed parent/checkpoint/child/export wiring.** This is not Windows qualification, deployment approval, FT research admission, Hermes/Registry signature or a resource grant.

Fixed target: `storage-ft-carrier-r1/MANIFEST.json` SHA `a1cf22671c0c731b3b40d8c7a441af5b6228651f29102eace720fb51efc3c428`, 15 files / 94,186 bytes. All listed hashes verified before and after testing. Faraday's source was not changed. Reviewer did not author this carrier; earlier DIO/sampling authorship is disclosed and is not re-reviewed as independently accepted here.

## Verified scope

- `runtime/qf_ft_fixed_carrier.py:99-116,118-145,167-239`: parent enters the original DIO `_guard`; exact task/input/claim/generation must match a durable STARTED reservation, pending checkpoint work is refused, and active paths must equal original DIO-derived paths. The carrier does not fabricate admission, reserve again, settle or refund. `PARENT_CALLSITE.patch` modifies only `_run_structured_backtest`; a directed execution of that actual patched method with declared material/process fixtures reaches carrier preparation before the original process call. Earlier materialization/list-strategies remain original steps, not a newly claimed bounded engine boundary.
- `runtime/qf_ft_fixed_carrier.py:233-294`: carrier reference is committed to the original reservation before command return. Child checks exact durable reference/status/claim/generation and expiry, then creates one task+input-derived `.once` marker in that checkpoint. A different requested output root cannot create a second committed carrier; replay/pending/claim drift refuse without releasing STARTED. A crash after durable head remains pending and cannot reissue. No new scheduler, grant, signing key or global ledger.
- `runtime/qf_freqtrade_offline_launcher.py:7-31` and carrier `:307-344`: exact installed sibling imports under `-I -B`, source checks before FT imports via metadata, original metadata helper, then export/log/constructor/start hooks before original FT entry. Tests check the real launcher with explicitly non-engine shims, and separately test engine-source pin refusal/module-path and hook guards. Neither source pins nor shims prove actual Windows venv module resolution.
- Parent rejects extra config/log/include/path keys and inherited FT/Python overrides before carrier creation. Actual original public-config construction is accepted by the strict selected config contract; log/command/audit escapes refuse. Resolved log writing is checked again before log configuration, Backtesting construction and start.
- On failures after child consumption, STARTED, carrier reference and `.once` remain; preexisting result bytes remain unchanged. No refund, terminal success, checkpoint reset, deletion, auto-retry or DSML/model execution is introduced. Fixed-export partial-file preservation is inherited, not rewritten or represented as a new full export review.

## Tests

22/22 PASS: 16 original author tests rerun in an exact isolated copy plus 6 non-author cases:

1. Actual patched Worker method reaches the carrier's command before `_run_process` (execution stopped at a sentinel, no engine).
2. Claim changed in the original checkpoint after preparation rejects the child, retaining STARTED and no new marker.
3. Expiry after child consumption rejects recheck, retaining the marker and refusing parent reissue.
4. Engine pin mismatch after consumption preserves marker and original result bytes.
5. Newly retained carrier/control files are measured separately from export/whole-task budgeting.
6. Rejected log configuration leaves checkpoint bytes unchanged, before new carrier writes.

The runner blocks sockets/shells and writes outside this review directory. One allowlisted Python `-I -B` child runs only a real launcher plus explicit non-engine shims with empty environment; no real FT, SDK, Provider, Windows, Hub or production checkpoint is used. Synthetic Owner/claim/admission fixtures are NOT production authorization. Only the test's dependency-root locator is changed in memory; candidate bytes remain exact.

Reproduce: `python3 -I -B review_tests.py --no-receipts`. `TEST_OUTPUT.txt` and `TEST_RESULTS.json` retain the first independent run. `INPUTS.json` fixes inherited manifests and relevant actual dependency bytes.

## Necessary limits, not new approval gates

The carrier's additional write group is not included in the old 34,615,296-byte export subtotal. One synthetic run retained four new files: carrier 44,739B, checkpoint state 1,832B, checkpoint intent 2,486B, child marker 109B, total 49,166 logical bytes. This excludes rewritten checkpoint head delta, transient pending/head files, allocation units and directory metadata. It is NOT a real capacity observation, worst-case whole-task bound or first-window baseline.

Source limits remain carrier <=128KiB, original checkpoint records <=512KiB each, and one child marker per task/input; interrupted operations/partials remain risk. The original all-task bounds input must actually account for the new control group as well as configuration, logs, materialization, cache/temp and retained failure files. No value is supplied or accepted by this review. Original DIO `execution()` still calls `owner.bounds_cover` before reserve/start; no fixture `true` is promoted to a sourced record. If that existing record is missing/inapplicable, the original HOLD remains; this review adds no issuer or parallel gate.

Lease validation is a bounded start snapshot and repeated local checkpoint check, not continuous Hub lease renewal or a hostile-administrator sandbox. Actual Worker/package composition, module loading from the selected FT2026.8 venv, current original task custody, source-bound whole-task allocation and admission remain Main's existing deployment/runtime responsibilities. Only apply the narrow patch/runtime closure to Main's composed source; do not overwrite sampling/USN R2 with the legacy base snapshot. Worker168 readonly diagnostic remains a separate frozen delivery and contains none of this carrier.

No return-to-author defect is required on this reviewed fixed scope. Broader production/whole-task guarantees are expressly unqualified rather than inferred from passing fixtures.
