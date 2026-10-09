# Profile163 Mismatch: Bounded Read-Only Diagnosis

Decision: source/evidence diagnosis complete. No native rerun, model call,
installation, remote read/write, source repair or runtime acceptance occurred.
The failed001 remains failed. Maintenance010 and frozen164 remain untouched.

## Proven First Cause

1. Actual task `qf-material-profile163-readonly-20261009-001`, claim
   `9456b9dbbb3248d0b52e7d8fd7be2b80`, failed at INSTALLATION_IDENTITY with
   INSTALLED_DSH_VERSION_OR_ENTRY_UNREVIEWED. Original evidence13728B,
   SHA256 `f1bf6e51fa2305a0b37fd0de5a4239c773bafebaac50fbf79ab21f53711e80c7`,
   was independently rehashed from the collected raw UTF-8, not reserialized.
2. `worker163-candidate/runtime/worker/deepseek_harness_canary.py:945-947`
   requires ALL of name=`@deepseek-ai/dsh`, version=`0.1.5-rc.1`, and the EXACT
   bin object `{"dsh":"lib/bin.js"}`. This error means one or more failed;
   it does not uniquely establish a version error or entry-file error.
3. Historical original recon `567d37fe...` and actual001 have identical
   launcher/delegate bytes AND matching SHA256 of the full package path:
   `D:\dsh\global\node_modules\@deepseek-ai\dsh\package.json`.
   That same selected package changed from6748B/`8da881a5...` to
   7333B/`0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac`.
   This proves changed content on the observed route, not who changed it or
   which installation operation caused it. Historical0.1.5-rc.1 is NOT a
   measurement of the current version.
4. The current receipt does not emit name/version/bin or the package raw body.
   Exact current values are therefore UNKNOWN in the inspected local originals.
   Source rejects before reading entry or Node bytes, before guard/pin audit,
   and before profile composition or TemporaryDirectory creation. SYSTEM and
   zero model calls are real observations. This is not a Provider failure,
   Freqtrade rejection, failed temporary cleanup, or maintenance010 regression.

## Existing D Candidate Reuse

- Frozen164 and original163 ZIPs contain byte-identical
  `deepseek_harness_canary.py`, `qf_research_profile_guard.mjs`, and
  `qf_research_profile_pins.json`. All three hashes are in RESULT.json. Thus
  publishing164 cannot by itself repair this profile mismatch. Do not change
  its frozen scope or make this separate failure an invented bootstrap gate.
- D I/O R1 `runtime/qf_research_d_io.py:20-21` covers the three Freqtrade
  backtest task types, not a DSH research profile. R2 does not supply a new DSH
  profile. Its storage/lease fixes cannot be labeled a DSH identity repair.
- Sibling `freqtrade-upgrade-capacity-20261007/harness-candidate-install-r2`
  and `harness-candidate-install-independent-r2/RETURN_TO_MAIN.md` preserve
  source-only installer2e57d681... for0.2.1-alpha.1, with fixed candidate
  isolation, source validation and CLI version/help checks. They explicitly
  exclude profile initialization and native installation acceptance. The
  official preparation document proposes
  `D:\qf-sidecars\harness-official-20261008\0.2.1-alpha.1`; that proposal is NOT
  observed current installation. Neither its name nor a version guess repairs
  this gate. No qualified current DSH research-profile replacement was found
  in this bounded candidate set.
- The real reusable route is the existing Worker
  `_execute_deepseek_harness_attestation` (`local_worker_client.py:3213`),
  `research_profile_v1` -> helper `research_profile_attestation` ->
  `_research_bound_installation` -> `prepare_research_profile` -> exact
  guard/pins. This handler does not consume a task-supplied DSH candidate path;
  adding a path param would not select one. No rerun or path switch is made.

## Minimal Return To Original Cloud Owner

First missing material is ONLY the already-read package's exact7333B original
or a bounded, hash-bound name/version/bin projection. Use the legitimate original
material route; do not rerun001/010, reinstall, invoke Node/SDK, or assume another
version. Existing read-only originals suffice for the content-drift conclusion,
but not for attributing which individual metadata predicate failed.

The minimum diagnostic change, if needed by the source owner, is inside
`_routing_installation`, immediately after `_routing_json` and before the
combined reject: record bounded sanitized field types/values and three mismatch
booleans alongside the already retained raw package identity. Do not dump config,
environment or secrets; do not loosen acceptance. This sidecar has NOT patched it.

Only if the actual new installation is then reviewed should compatibility work
be considered. Account for the embedded JS gate (around318), Python gate945,
native prepare branch1644, and actual profile guard/source pins. A top-level
version allowlist edit alone is not compatibility. The dependency pin list does
not contain the top-level `@deepseek-ai/dsh`; its existing exact pins are still
required and cannot be replaced by the observed unreviewed package hash.

## Offline Evidence

`offline_repro.py` parses the original helper AST and evaluates ONLY the exact
metadata predicate with five clearly synthetic cases: reviewed control passes;
wrong name, wrong version, wrong bin and extra bin key all fail. No Worker import
or helper invocation occurs. The extra-key case also shows why the Python exact
object gate cannot be treated as merely the JS `bin.dsh` check. These cases prove
error-code ambiguity; they are not fabricated actual package metadata.

The same script rehashes the original raw receipt, verifies historical/current
path identities, and compares the three ZIP members without extraction. All
five cases and three member comparisons PASS. RESULT.json is create-only;
rerunning in place refuses overwrite. To reproduce, copy only the script to a
new sibling diagnostic directory at the same depth, then run with Python -I -B.

RESULT.json:8232B, SHA256
`7469fdef97c656920d884e588e6ef73ab6a4e07a7be137e02a4663a1086ad67d`.
Scope is local source/evidence only; no overall cost-zero or business acceptance
claim. No Cloud implementation, frozen candidate, publication or original
failure record was modified.
