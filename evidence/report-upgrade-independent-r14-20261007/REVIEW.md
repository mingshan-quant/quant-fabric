# R14 independent delta review

**LIMITED GO: the candidate is eligible for the original integrator's controlled onsite qualification/adoption. Actual R14 installation is NOT established by this review.** No paid, SDK, financial or business-execution approval is created.

Repository: aba415319ming/quant-fabric

- Payload: 3376241156982e88d5edee58a2aee109f037f0d9
- Metadata: 04afbd5b3c740459034fdbb68c7bb13d0ed2cf5b
- Manifest: evidence/report-legacy-json-types-r14-20261007/delivery-manifest.json
- Manifest SHA256: 228ef4470691b8040bb8547298a7d587c1763e576df35dead35e2e90dd8ce541
- All 13 payload files / 319923 bytes independently matched; eight runtime member pins are in independent_delta.py

Only operating_report._known_legacy_front changed. The seven other runtime members, fixed old renderer and source-profile pins are identical to R13. Strict integer revision checks and type-preserving JSON comparison close the last R13 regression.

## Actual independent results

The included standalone delta ran against the exact R14 files, exit 0; all six cases passed:

- Integer revision and reordered-key positives accepted
- Inner revision true and 1.0 rejected
- Nested observed_count false and 0.0 rejected
- Both the legacy predicate and actual read_ready agreed; candidate/fixture/read files remained unchanged

The fixture was frozen during the preceding independent review using the separately verified original 8687-byte frontend, SHA256 ebf535f8a4ae9344c81511aa4817a6555a85f76b313ad0486fe55a114d7ffe76. All fixture data and custody are synthetic, not production seals. Its MD is historical-renderer output. The optional absolute-path display helper is isolated; parser, renderer, custody and legacy gate are real candidate functions.

## Reused evidence and limits

R13 descriptor recovery and common-lock source-integrity fixes already passed narrow independent checks; their implementations are unchanged. Result SHA256: 354a520931b9940003a6331af2e3c5497d5763813dcc5f6acd70fd0bfca3045b. The two earlier pseudo-legacy cases were rejected in R13. Runtime-wire GO and prior closure/concurrency evidence are reused, not rerun. Author suites were not run.

No live collection, generation, delivery, upgrade, SDK/Provider or financial action occurred. Actual sealed replay was not repeated; the coordinator's earlier onsite R13 positive remains separate evidence. Fresh live preimages, locks, governance and adoption remain the original integrator's responsibility. Financial HELD and 001/002 restrictions stay unchanged.

## Reproduce

From this packet, run:

python -B independent_delta.py PATH_TO_STAGED_R14_PAYLOAD

The argument contains candidate/ and upgrade/. It must be a staged directory, not a live report directory. The script verifies all eight runtime pins, copies the included fixture to a temporary directory, reconstructs the duplicated MD message and tests only the type-identity delta. actual-results.json is the captured output. SHA256SUMS covers this packet.

Harness note: an initial run passed report as_of instead of window.end to read_ready; the script was corrected, with no candidate or fixture change. The included output is from the corrected run.
