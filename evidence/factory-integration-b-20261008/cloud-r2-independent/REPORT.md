# Cloud SourceNamespace R2 independent bounded review

## Conclusion

LIMITED_ENGINEERING_CHECKS_QUALIFIED; RUNTIME_DRIFT_NOT_QUALIFIED.
Original F1/F2/F4 are blocked in the bounded retest. Original F3 remains, with
the newly sealed loader/receipt ABI still leaving canonical24 and final
namespace/shared-byte recheck gaps. No economic, governance, deployment,
payment or Hermes acceptance. Old r1 failures and conclusions remain unchanged.

## Fixed Identity

- Payload: a904c23e4cb799fdd406c58e6ae5108b99f89065.
- Metadata: 37e2e9159efd00a8ce901f93053faece14a31808, direct payload parent.
- Correct namespace: evidence/source-namespace-compat-r2-20261008.
- Manifest: dbf06621e2a3bce105a2733a34ba6ddc4dc962a7cde77fafd1769b510cc12334.
- Delivery: exact 16 files / 164232 bytes, SHA/size/Git blob verified.
- Migration: 56f3246ee4f6294f973586d1e7e0c519d39e0355c0244ea82c1d819a79a90b20.
- Versions: 5fc33ee322dd2020b53537718121cfea6bc1be5e565a46f6015bc88f17987caf, identical r1 bytes.

All inputs were read using fixed git show, never checkout or fetch. Fixed
snapshots are under fixed-r2/fixed-r1; actual40 preserves the referenced bodies.
INPUT_VERIFICATION.json records each source's exact provenance and hash.
The initial wrong r1 path was corrected explicitly by the human before r2
extraction; no old manifest was relabeled as the new payload.

## Original Four Findings

| ID | R2 result | Independent reproduction |
| --- | --- | --- |
| F1 | Blocked | Actual36+4 cold imports and CURRENT20 work; unknown support preloads fail before mapped migration import. Cases 01/02. |
| F2 | Blocked | Clone the actual qf_process_scope module's entire dict, replace ProcessScope, inject into sys.modules; sealed record rejects the unknown object in namespace_loaded and resolve. Case 03. |
| F3 | Persists, P2 | Mutate canonical24 active_root_contract.py during mapped new-receipt callback: resolve returns base scope, namespace_loaded still passes. Case 05. |
| F3 | Persists, P2 | Mutate namespace qf_process_scope.py during the final mapped new-receipt callback (second mapped new receipt, third new receipt overall): resolve returns; a later namespace_loaded detects the drift. Case 06. |
| F3 | Same affected ABI | Mutate shared qf_native_cashflow_v2.py during that final callback: resolve AND namespace_loaded return success. Case 15. |
| F4 | Blocked | Inject late qf_process_scope preload after prepare; resolve rejects before any remaining import_module call or signed callback. Case 04. |

Precise locations in fixed-r2/runtime/hub/research_supply_migration.py:
canonical24 check at 803-810 precedes callbacks but is not repeated in the sealed
authorization or final return. source_namespace at 603-625 validates bytes
before its signed_receipt and checks only pointer afterward. resolve at
818-821 calls namespace_loaded before final source_namespace and returns
without a subsequent byte attestation. check_modules at 389-413 checks only
flat40, not shared math. Thus a later explicit attestation detects flat drift,
but does not undo resolve's returned success or cover shared bytes itself.

The write callbacks are test instrumentation modeling file changes at a
boundary. They are NOT a claim that real signed_receipt writes files, NOT
proof that a real HMAC/Registry signature accepted, and NOT an OS attack.
No broader arbitrary-Python attacker or new OS sandbox was evaluated.

## Directly Affected ABI

prepare_namespace_loader executes from the candidate's pinned physical file,
under a construction alias before canonical project imports. Its v2 scope adds
exact four execution_source_pins; primary36, canonical24 and descriptor20 stay
distinct. Old v1 scope and old8b459 installer cannot supply the required witness.
Main's entry must use this ABI, but actual Main integration was NOT tested here.

Independent case 07 observes actor import only after mapped old/new callbacks
and sealed seed old/new callbacks. Cases 08/09 exercise unmocked original
receipt parsers: synthetic receipts are rejected before actors. Original
signature validation AST is unchanged (author test rerun). No positive real
signed acceptance/currentRoot/Registry event was supplied or manufactured.

Pure preparation requests no future own receipt (case10). Missing support/v1
scope, missing witness and final pointer drift fail closed (11/12/14).
Readonly effects reject True/0/None substitutions, and prospective transport
admission is denied for sequences1/2/3 (13). Those checks use actual40 and
actual canonical24 byte pins but synthetic Root/policy/descriptors/Source60
and success callback authority, explicitly not original runtime acceptance.
Neither math engine nor consumer functions nor Providers nor Workers ran.

## Verification And Reproduction

Author targeted tests: 15/15. Independent bounded scenarios: 15/15 assertions
satisfied, including three defect assertions; this is NOT an all-security-PASS.
Raw outputs: AUTHOR_RAW_01.txt and INDEPENDENT_RAW_01.txt. Observations persist
after every finding in INDEPENDENT_OBSERVATIONS.json. Original real24 migration
4732b760... and versions2918dc49... are used as canonical baseline bytes.

From this report directory, with local Python3.13 and no network:

```sh
python3 -B review_runner.py author
python3 -B review_runner.py independent
```

Test names05/06/15 in independent_tests.py isolate F3 mutations and exact
receipt origin/count. Commands/results and raw logs retain sequential attempts.
INPUT_POSTCHECK.json confirms unchanged fixed delivery, actual40 and original
math fixtures. EVIDENCE_MANIFEST.json binds the report, logs and fixed inputs,
excluding disposable test roots. It is an integrity list, not a signed receipt.

Main disposition: keep runtime candidate unqualified while F3 remains. The
checks that improved may be retained as limited engineering evidence only.
Existing Mission, original claim/package/fees and financial hold are not changed.
