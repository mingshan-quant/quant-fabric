# Hermes independent review — SOURCE24_LOADER_EXACT_R14_RETIREMENT_V1

Reviewer: cloud-hub-01 / Hermes (governance adoption + independent acceptance; not the Builder)
Reviewed at (UTC): 2026-10-03T03:51Z
Decision: APPROVE_EXACT_ZERO_ECONOMIC_RETIREMENT
Scope: SOURCE24_LOADER_EXACT_R14_RETIREMENT_V1
Review resource: one native session, 28 turns, 360s, CPU 40%, 768MiB, no automatic retry
(separate from the phase resource's 0 paid calls; this native review is not charged as an economic run)

## 1. What was reviewed (and what was NOT)

Reviewed: only the NEW wrapper's new authority / resource / replay guards, plus the
original CAS/fences the wrapper calls. No implementation, no production
retirement/rollback, no transport release, no research allocation/dispatch, no
QQ/mail, no Worker task, no funds/budget/canonical change were performed.

Cloud built and delivered the new wrapper; Mac prepared unsigned custody plus two
deterministic serialization tools. Neither Cloud nor Mac issued a Hermes decision
or signature. The Builder proposal is explicitly PROPOSED_NOT_AUTHORIZED /
issued_by=BUILDER_PROPOSAL_NOT_HERMES. The decision recorded here is Hermes' own.

## 2. Independent verification (actual bytes, not claims)

- Wrapper: installed retire_r14_versioned.py = c772bbcc3c8a4eb7775f122b313b7807dbb8d3cb6877ae3b09a0d6258f48729c = declared pin (also the qualification ENTRY_PIN and delivery entry sha).
- Engine: prewrite_r14.py = ca15df1fbaf50418a4221d49e152425b47ddd830b80be5f26d209e18c987deab, unchanged; pinned by sha before exec.
- Accepted loader files/binder unchanged (byte-identical): prewrite_r14.py ca15df1f, qualification_adapter34.py 940ed899, loader_custody_helper.py 3f1cb0f7, prepare_native_intake34.py 5722f85b, installed_sources34.py c367980c, loader-binding-manifest.json f38a2de0.
- Original R14 limited accepted scope + signature d198df85e744110165f766250f262636e73f952ea42f07f5b62f31f95cb4cb0c unchanged; read-only signature does not authorize new retirement (wrapper enforces this).
- Config CAS bytes: live 09_configs/research_settlement_receiver.json = ed3b86024504af8c9a1d19a53b962ee5919f4fca33ff7a427af0cc462d6b0919 = proposal before; engine encode(dict(config,enabled=False)) = 105823b7ef2ca7cb9090bfb691b6be951953fb97b17abf45dfa3f071567aaabd = proposal after = prepare-formatter digest (encoders agree).
- Target is exactly the spent epoch: enabled=true, epoch_id=successor11-terminal-r7-20261001; event a2848155…d686be matches engine EVENT/CONTROL.
- Root: active_root_sha256 30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619 = actual root bytes = current_root_package.json.
- Delivery: delivery-definition.json re-verified 12/12 payload rows exact; original qualification manifest 3510f3ac… and signature d198df85… byte-exact.

## 3. Test run

Command (from the loader-retirement-r1 Cloud custody dir):
python -B -m unittest -v test_retirement_entry
Result: Ran 19 tests in 2.100s — OK, exit 0. Old suites not rerun (per scope).

Crash after rollback config-CAS before receipt: completed retirement cannot re-arm
when restored config (guard reads config inside the original fences before
phase_write); partial retirement without receipt still resumes; explicit current
rollback can finish the missing receipt. Wrong / expired / current-signature /
Registry / inventory / overlapping-pin cases fail closed. Crypto and historical
material boundaries are explicit mocks, not production evidence.

## 4. Limits and express scope of the signature

- One spent epoch retirement; one owned-config-only rollback; 0 paid calls; 0 Worker;
  4h decision window; no retry / refill / refund / resource reuse.
- The signed retirement manifest declares registry_role=CURRENT_FROZEN_DELIVERY and
  production_execution=true because the spent-epoch config CAS is a real
  installed-path mutation. This is expressly limited to this scope only — NOT
  project-wide, NOT economic, NOT production-transport acceptance, NOT an
  allocation to successor12 research.
- Affects only this spent engineering receiver registration/completion and
  enabled=false CAS. Source24 V2 release and current active successor12 policy are
  separate and unchanged.
- No production write in this review; freeze reports production_executed=false,
  registry_consumed=false. Runtime prerequisites (fresh current signature/latest
  Registry under real crypto, physical locks, >=4GiB recovery, exact ownership)
  remain required at execution by the original operator/Mac integrator.

## 5. Notes recorded

- delivery-definition.json custody copy (r72 path) sha e09083268f3b31a918ccd811902d82a203e0811238a36f317193dbf335eda0cf pins commit 540132000de5fa270582d0e2c7b7d741f13362cb, while the mission cites Cloud latest commit 34a352b; reconciliation is by exact per-file bytes (12/12), and the qualification pins commit + per-file hashes, not the definition sha. Also differs from the earlier stage PIN 27cd9bb1… for the pre-revision custody copy.
- The delivery README still says the namespace is "not an observed production installation" while Hub has installed the wrapper; the on-disk installed sha equals the pin. Documentation-state note, not a byte conflict.
- The READONLY prewrite live result.json + stdout.raw exit0 at 02:50:23Z is prior evidence, not current authority, and was not rerun.

## 6. Verdict

No P0 blocker. Guards present, fail-closed cases exercised, zero economic, one
reversible owned-config path. Decision: APPROVE_EXACT_ZERO_ECONOMIC_RETIREMENT
for the exact wrapper + resource only.

## 7. Adoption and acceptance outcome (distinct layers, captured separately)

- Decision layer: retirement-native-review/hermes-resource-decision.json (reviewer
  cloud-hub-01 / Hermes; decision APPROVE_EXACT_ZERO_ECONOMIC_RETIREMENT; scope
  SOURCE24_LOADER_EXACT_R14_RETIREMENT_V1), adopted by Hermes, not the Builder.
- Freeze layer (serialization only; inspected first: no signature/Registry/mutation):
  freeze_retirement_decision.py exit 0 → status HERMES_DECISION_FROZEN_NOT_SIGNATURE,
  manifest_sha256 f5713cf1350bd0bce4dcc1cd1c49e3d23ec31c1bf161bae586d2a639a9e02977,
  resource-decision.json created (sha b72e7b99a9c794e1da77bdacaa3788e4f730a771d40795221ccf5253686e7d49,
  status AUTHORIZED, issued_by cloud-hub-01 / Hermes, window
  2026-10-03T03:51:55Z → 2026-10-03T07:51:55Z).
- Acceptance layer: unchanged original 10_scripts/hub_canonical_accept.py,
  --validate-only ACCEPTANCE_VALIDATION_PASSED first, then ACCEPTED_WITH_NOTES.
  Exit 0; acceptance record
  15_hub_acceptance/b295b44967723eae2b736de7c6a637547de9d59d2572849ded8b9355623bae1d.a4807587e1344159888ef34d5e0d0acb.json
  (sha f0af053bf6f254ff21580f11db3c15745605c988c1b4de0798d070a0d95092fc),
  reviewed_by cloud-hub-01 / Hermes, manifest_sha256 matches f5713cf1…,
  active_root_sha256 30efd540…, HMAC-SHA256 signature present (64 hex).
  P0/P1/P2 review snapshots written under 15_hub_acceptance/review_snapshots/
  b295b449….{p0,p1,p2}.json (sha-verified). Signing key was not read manually;
  no Builder self-signature.
- Registry layer: NOT consumed. No Registry write, no queue write, no transport
  release, no successor12 change, no production write in this review. Any later
  Registry refresh (including an atomic 04_reports sibling write under a readonly
  sandbox) is separate and is not claimed here; the genuine signature is available
  for the original operator to consume.
