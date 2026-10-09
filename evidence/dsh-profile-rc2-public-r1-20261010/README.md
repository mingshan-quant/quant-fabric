# DSH 0.2.0-rc.2 public-source/profile compatibility preparation R1

Same Cloud task and original source branch. Main owns Windows/package/Hub/D-directory integration.
This is a runnable passive inspection candidate, NOT a replacement model runtime or an installed qualification.
No existing canary, guard, source pins, frozen R6, Worker client, D initializer or production file is changed.

## Fixed materials actually consumed

Main commit a0208c9b024647c59528258adfcb1a23d21a09a0:
evidence/profile163-native-20261009/public-package-match/
0.2.0-rc.2.package.json, 0.2.0-rc.2.metadata.json, RESULT.json, EXACT_GATE_REPLAY.json.
Package7333B SHA256 0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac
is now known to be @deepseek-ai/dsh 0.2.0-rc.2, bin exactly {"dsh":"lib/bin.js"}.
The earlier metadata UNKNOWN is a historical observation, superseded here; the earlier
profile163001 failure and a34ce4a receipt are not rewritten.

We downloaded ONLY the five small official npm source archives, verified their registry
SHA512 integrity, and read public text without installation/execution. CLI archive24265B
SHA256 bd27847c445cd68a565ac1f91c06bbbcc7639ef93071f678bb59c5ebaff38859.
The CLI package raw bytes exactly match the Main-fixed7333B original. Full source/provenance
is in inputs/OFFICIAL_PUBLIC_BYTES.json and OFFICIAL_SOURCE_RECEIPTS.json.
SRI/hash agreement is source custody, not verification of an npm publisher signature.

Actual Main helper at db074e8aa9522aa7d8172a261585c0e8a5d71eeb:
runtime/worker/deepseek_harness_canary.py 120105B
SHA256 1c937abd84dac9ccbd4a5d9f82c900400a22f8ef203919098d82dea54d1129d5.
All Python, embedded-JS and native-prepare version gates remain at0.1.5-rc.1.
The same commit's guard source was actually read; its pins.json GET returned404.
That Git absence does NOT establish the file is absent on Windows.

## Source-grounded compatibility findings

1. rc.2 CLI still exposes lib/bin.js and --profile headless / --patch. This fact alone
   does not prove old guard or actual installation compatibility.
2. lib/profile-boot-BZ2ZjNWi.js prepareProfile writes cordis.yml; loadProfile can initialize,
   normalize and remove link projections. bin.js loadLayeredEnv reads environment files.
   Neither importing/running the CLI nor using --dump-config is our passive inspection.
3. dsh-app-boot loadProfileDirectory/composeEntries still exist. It now accumulates
   skippedBundles on unreadable/incompatible bundles and permits profile-version exemptions.
   Any future composed-profile qualification must require skippedBundles.length===0 and
   explicitly bind exemptions; layers alone are insufficient.
4. Official base patch uses @deepseek-ai/dsh-settings; old guard KEEP requires
   @deepseek-ai/dsh-settings-file. This is a real owner/API migration, not a version label.
   Future model-guard migration requires the actual settings/model/LLM/agent APIs and
   selected effective profile. We intentionally retain the current guard rejection.
5. Runtime resolution is contextual. A CLI-hoisted dsh-home-paths file cannot prove what
   dsh-app-boot resolves from its own origin. The inspection captures both and refuses
   differing paths, even when the public package bytes are identical.

## Fixed candidate entry and exact ABI

Place these two separately pinned files adjacent to the ORIGINAL installed project guard
and pins in a qualified Worker package, without overwriting either original:
runtime/worker/qf_dsh_rc2_public_snapshot.mjs
runtime/worker/qf_dsh_rc2_public_plan.json

Parent's fixed invocation, shell=False, no task-selectable argv/path:
  <original route's independently bound node.exe>
  --no-warnings
  <absolute installed qf_dsh_rc2_public_snapshot.mjs>
  --inspect-installed-public

The module rejects every other CLI shape and non-Windows production execution.
Installation is literal D:\\dsh\\global\\node_modules\\@deepseek-ai\\dsh.
No install/home/root selector, Node options, foreign code import/eval, subprocess, network,
profile/config getter, SDK, model, .env, credential store, setup or source write exists.
Clear NODE_OPTIONS/NODE_PATH before Node starts; checking inside the child cannot undo a
preloaded Node hook. Main must bind node.exe and the two candidate bytes before launching.
This is an interface for Main's original bounded maintenance caller; no existing Worker
handler was changed or falsely described as already wired.

stdout is one <=64KiB UTF-8 JSON object. rc0 means only all17 specified public source
identities plus final byte rechecks succeeded. rc2 means held public inputs.
status PUBLIC_SOURCE_IDENTITIES_OBSERVED_NOT_PROFILE_QUALIFIED always includes
runtime_qualified=false, profile_qualified=false, model_execution_authorization=false.
Adjacent project guard/pins are observed hashes, not synthesized or newly accepted pins.
A source-only observation cannot be substituted for research_profile_v1 or a wire proof.

Fixed source read bound:524288B/file,1MiB/pass,17 public pinned files312318B plus bounded
manifest lookup/adjacent observations. No tree walk, generic snapshot or raw file export.
Links, resolved escape, truncation, source mismatch, missing input, nested origin mismatch
and final drift remain explicit HELD. Only static error codes are serialized, no stacks
or arbitrary exception messages. The inspection checks file/link/handle byte stability;
it does NOT claim a full Windows ACL/reparse/OS/network sandbox. Main retains native
custody/parent restrictions and original result capture. The module writes no files.
A Main caller must retain original stdout/stderr/rc before interpreting these statuses.
Do not dispatch a failed001/010 again or create a new task solely from this source package.

## Exact next Windows inputs, with hashes available before sampling

The17 package-relative paths, expected bytes and SHA256 values are exhaustively listed
in runtime/worker/qf_dsh_rc2_public_plan.json, SHA256
2a08f3e962a53db677006cd1f93fb30a1021cf018cdd2939f9a77f0d8a6c57f2.
Required selected roots: CLI plus dsh-app-boot, dsh-home-paths, dsh-headless, dsh-base.
The collector reports actual require.resolve origin/path and every match; it does not
request all lib/ or copy arbitrary transitive files. No future receipt is a construction
precondition. If a mismatch occurs, the exact role/path/hash in the report is the next
bounded input, not an excuse to change all pins or install another version.

For the *subsequent* actual profile/guard adaptation, Main's original legitimate
model-free source/getter route should provide these precise NONSECRET facts:
- original shim-selected DSH_HOME path identity, matching original home-selection
  path_sha256 59adeaa6d8a3bf213574d9c660da55d1eb2eb6678ac915b435efce142dc6aed7;
  do not guess a replacement home or search all profiles;
- selected <DSH_HOME>/profiles/headless/package.json byte identity and only the
  dsh.profile.bundles array; the existing home/patch contents and .env are NOT requested;
- loadProfileDirectory's complete skippedBundles and profile version-exemption identity,
  actual bundle package origins/patch hashes, plus composed entry ids/names/disabled
  and isolate/intercept/filter/inject *shape*, without config values or credentials;
- the active Worker package's two ADJACENT public project files:
  qf_research_profile_guard.mjs and qf_research_profile_pins.json exact bytes/hashes.
  The collector records these identities; public guard source/pin list may be supplied
  by exact original package members, not by recomputing arbitrary installed pins.
- only after those facts show required owners, the specific rc.2
  dsh-settings, dsh-agent-default-model, dsh-agent, dsh-agent-loop, dsh-llm and
  dsh-deepseek-llm-api-extensions package manifests + actual resolve entry/used API
  source identities. These are the six original guard call roots, not the entire
  dependency tree. Need is conditional on the actual profile; no model starts.

No exact installed-node/profile/guard/wire compatibility has been asserted. The original
D_TEMP failure is Main's independent scope; this package neither creates its directory
nor supplies a paid proposal. Original budget100,4.390912 worst-risk/UNKNOWN and all
spent/failed objects remain unchanged.

## Validation and custody

Node24.19.0/Linux/Python3.12.14 Cloud; actual requested model routing NOT_EXPOSED.
13 isolated Node cases passed; official bytes are copied into disposable synthetic
directories; no upstream module executes. Cases include metadata/entry drift, nested
origin substitution, link/escape, hardlink custody, post-read drift, cached-resolution
candidate insertion during inspection, missing pins/deps,
fixed CLI and real upstream settings/skipped-bundle/write semantics.
The first default reporter only exposed1 file; the same narrow test file was repeated
with isolation=none/TAP to expose12 actual cases. A final graph-presence drift case was
then added and the affected file passed13 cases; all native outputs are preserved.
No Windows/native/Provider/profile run occurred. Main owns applicable independent review,
controlled caller integration and original Windows sampling. No signing or activation.
