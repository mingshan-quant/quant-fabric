# Independent engineering review — Source24 versioned read-only loader integration r1

review_id: loader-native-review-loader-integration-r1-20261003
unit: qf-native-loader-integration-review-20261003
subject namespace (Hub): /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/loader-integration-r1
scope: SOURCE24_LOADER_READ_ONLY_PREWRITE_V1
reviewed_at: 2026-10-03T02:45:13Z

## 1. Loaded reviewer identity and independence scope
- agent: Hermes Agent (cloud-hub-01 governance acceptor), source_id `existing-hermes-governance-acceptor`
- runtime: hermes 0.21.5, build f97608f178d1, staged 20260927 (`/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged`)
- provider: deepseek; model: deepseek-flash; reasoning: high; toolsets: file,terminal; max-turns 20; run-budget 240s
- captured from the native unit's `invocation.json` argv (authoritative request), not from prose.
- Independence: builder = OpenAI Codex (manifest `builder` field; cloud task 01a0fea2-92db-7268-a6ac-326d6661102f); reviewer = Hermes governance acceptor under a distinct native capture unit and distinct authorization ref. Builder != Acceptor; the reviewer implemented, deployed, signed, and registered nothing.

## 2. Deterministic hash verification (all reproduced from live bytes)
Unsigned manifest (both namespaces, byte-identical): f38a2de010c07d506658d55e2a2faa19dfb80d31bfb36dd94a0017ee7343eac5
Five new files: installed_sources34.py c367980c…19c9def; prepare_native_intake34.py 5722f85b…c6296fa5; qualification_adapter34.py 940ed899…6e4dab3; loader_custody_helper.py 3f1cb0f7…0e3022d; prewrite_r14.py ca15df1f…c987deab
Current Root: /opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v9.txt = 30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619 = the manifest's `active_root_sha256` (not stale); pointer current, and R2_FROZEN/root_pointer.snapshot.json is byte-identical to the live pointer (ba8287dc…c94f8d).
Original six source-binding refs (all reproduce, no mutation): a1-qualification b62169c7…dae3383; policy-template 9e5afaaf…d987148; source60 manifest a084a69e…076e5f6; original intake 0f759984…7d9324b; original adapter cb147bba…a0a180a; original factory a081b52f…c642b211.
Original helper cecb84c4def7f5d0497eba7d6d4413617eee05c69eaa838bdc514d81118598d4 (live, registration-recovery-r10).
Original R14 caller f3961a84fe0323286938cf7e43b2b86a0a1b8a9dcc44872b91cb3f322420163c (live, receiver-terminal-r14); the candidate fixture is byte-identical to the live original.
SOP-2.16 f5675939c00903a0c6587a0e1ac1f459d36001d695f5881b67ea0626e93a854e and delivery-definition 27cd9bb1ae29cddad51bd715f9c5735f9db42798be3415cadb44fbe497b058e9 both reproduce.

## 3. Focused integration tests (mission-required run)
cwd: cloud-integration-r1/candidates/.../transport-initial-r12/loader-integration-r1
command: `python3 -B -m unittest -v test_versioned_integration`
result: Ran 9 tests — OK — exit_code 0 — wall 2.253s (receipt declared 0.885s on the builder machine; timing only)
Old 31/9/7/17/16 suites were NOT rerun.
Mocks are explicit and scoped: authority/Registry acceptance, missing historical A1/template/old-module materials, H63 child bytes, factory.installed's /opt accepted-material boundary, and R14 physical/hash/inventory/fences for the control-flow case. This proves routing/parser/control flow only, NOT full live gates.

## 4. Negative checks (fail-closed behavior, no live write)
- old binding repin → `original_binding_unchanged`, factory_selections=0
- new factory byte drift → `pin_drift`, factory_selections=0
- nonaccepted new binding → stops before intake import, factory_selections=0
- overlapping finder on second entry → `conflicting_source_finder`, loader_calls=1
- missing real R14 material → exact_scope stops; recheck stops at physical_file; loader_calls=2 same finder
No negative check wrote live or weakened signature scope.

## 5. Scope controls
- Both the manifest and all namespace JSON contain no `signature` key and no `frozen_review_criteria_required` key; the acceptance tool therefore used the original generic path: review_controls.required=false, review_independence_state=LEGACY_ACCEPTANCE_CONTRACT. No criteria pre-registration was invented and no August lease-only criteria were borrowed.
- Caller CLI: requires --loader-binding-path/-sha256, runs exact_scope → make_plan → fenced recheck, prints VERSIONED_LOADER_PREWRITE_GATES_ONLY_NOT_RETIREMENT with phase_write_executed=false; never calls phase_write/rollback. Legacy write/prepare/register bodies remain historical copies and are not a callable route.
- Manifest remains PROPOSED_UNSIGNED. Per SOP-2.16 §4 the qualified signature/Registry event must be demanded by the runtime AFTER this acceptance, never as a precondition of the review, and the live read-only prewrite must not be run before that exact new applicable acceptance.

## 6. Acceptance recorded (by the original tool, not self-written)
tool: /opt/quant-fabric/10_scripts/hub_canonical_accept.py (original, unmodified, sha256 b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d)
manifest: the exact loader-integration-r1/loader-binding-manifest.json (f38a2de0…)
decision: ACCEPTED_WITH_NOTES, limited to SOURCE24_LOADER_READ_ONLY_PREWRITE_V1
delivery_identity: 604dec72a3872d5a155db6939823cbf0dc1442b584e412481fde7f0781861310
acceptance_path: /opt/quant-fabric/15_hub_acceptance/604dec72a3872d5a155db6939823cbf0dc1442b584e412481fde7f0781861310.5fcf8cb5d2c14320804f8a86b789c096.json
acceptance_sha256: 6c7306a57b0740c04c6497413f668f4259d2bf0b10f5654023b6d4a8cd709cd8
snapshots: p0 6f51dc4a…bbcbf, p1 1c82477b…fc176, p2 eacae5ab…57a67 (read back, match the record)
The signing key was NOT read manually; the tool read it itself.

## 7. Explicit non-claims
Not accepted-v4 transport, not retirement authority, not research/economics, not production replay (NOT_RUN_NO_ACCEPTED_V4_SCOPE). The existing R14 ACCEPTED_WITH_NOTES (61af6665, EXACT_POST_REGISTRATION_TERMINAL_ONLY) does not cover the new files and no original signature/resource was reused. Real Root/Registry/H63 material, real six scope files, real installed Source24 closure, and real R14 proof/config/resource/inventory/fence inputs still require the original Mac/Hermes chain.

## 8. Restricted-unit observations
The acceptance step writes only under /opt/quant-fabric/15_hub_acceptance (in this unit's ReadWritePaths) and succeeded; it needs no 04_reports temp sibling. No precise tool failure was encountered during this review. Default-registry refresh behavior was not exercised or re-scanned.
