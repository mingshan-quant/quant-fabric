# R4 Fixed HOME No-Op Closure

Status: complete offline source package; independent Gauss affected review pending.
This is not native production qualification, staging, publication or sending evidence.
Only Main executes with its existing protected authority. No additional Owner grant.

## Fixed Binding

- Old spec: a4b3267987bb5653a4e72ec3264a8985706673d3156fa7df57997ee58f809223.
- R4 current spec: 63a2b4d6a95b57566a796af6d856db538919aea5fc353873a7c86d401af02ce2.
- New entry: 951e4afabc86e6489ee93a5f45838c7b3e619e3efe0551497a998a6a8b69aa5b.
- New report: d8c1aeece3bb29d4099a8aeaf36acec0206f8904c02d2950ed4a4331c952c580.
- Initial undeployed R4 spec 32899ae303c4538b6b6ccd845dc332d637fcb3c626f04733d69f8fae3b2df5fd is superseded, preserved in initial-r4-snapshot.tar and its original version slice. The sibling publisher has its own complete initial snapshot. Neither initial spec is a production preimage: current old slot remains actual a4b326.
- Original eight SDK binding remains f451695e988fac727fecb378987a61725b0cf70a4a2f10759a806a78c7c03a50. It is not HOME authority.
- New HOME initialization binding is separate: release/HOME_NOOP_BINDING.json.
- Whole source pins cover config_home (85f5e604...), config (d8118b06...), config_backups (a923aeb1...), hermes_constants (5d43e610...), plugins_discovery (4abc9492...), providers (3c501393...). Full hashes and byte counts are embedded in the report, not mutable runtime sidecars.
- Supplied config.py and hermes_constants.py JSON slices are labeled source cuts, not executable full modules. The mandatory call-map evidence preserves original function text; original full constants remains in frozen R3 SDK originals. Runtime checks actual protected full source bytes against their whole-source pins, then loaded native code against same-interpreter compilation. No source cuts are installed as SDK modules.
- Native SOUL predicate is resolved from pinned original config imports/definition; its actual protected source, identity and loaded code are captured per invocation. No replacement heuristic, managed-mode emulation or SDK monkeypatch is installed. Fixture-only predicate and config parsing seams are not deployment objects.

## Current HOME Contract

HOME stays /opt/quant-fabric/09_configs/hermes. HERMES_HOME must name it; HERMES_MANAGED, HERMES_HOME_MODE, HERMES_UID and HERMES_GID must remain unset. No .managed marker.

Each guarded invocation captures current protected HOME plus its original ten skeleton directories, backups and backups/config. Skeleton directories must already be root-owned 0700; other protected backup directory modes are preserved. Actual metadata has backups parent 0755: this package does not repair it to 0700.

Every protected path and ancestor must be canonical, non-symlink/non-reparse and not group/world-writable. Only the previously pinned PM installation alias remains allowed under the unchanged R3 helper. HOME objects get fresh current identities, not permanent historical inodes. Files must be regular, single-link and protected; config/SOUL/latest good are read stably with a 1 MiB bound each. SOUL must satisfy the original native nonlegacy predicate. Current config must be byte-equal to the native reverse-name-selected latest good. All original legacy sibling sweep globs must be empty.

Only mkdir on the already existing qualified directories and chmod(0700) on already-0700 HOME/skeleton are permitted. Same-mode chmod is a real metadata syscall and may change ctime. Directory dev/inode/type/mode/UID/GID and canonical protected paths remain equal; directory mtime/size/nlink/ctime are not shared-content locks. Unrelated existing Gateway/session/log writers may update those values without refusal. ctime observations report changes without attributing them to our chmod or any particular writer. Critical config/SOUL/selected-good file identity/mtime/ctime/content and SDK source checks remain strict. Bounded in-memory observations (latest eight scopes) are included in the R4 no-send preflight JSON, including refusals after qualification. No new disk ledger or controller is introduced.

Native HOME functions, plugin configuration, provider discovery and backup skip logic execute unchanged. This process gains no config/SOUL/backup/memory writes, creation/repair, permission/ownership change, legacy move, network or process creation. External-writer coexistence does not authorize this process to write the same paths. Original first failure remains sticky even when native SDK exception handling swallows an exception. Config, SOUL, latest-good name/content or directory inode may legitimately evolve between invocations and qualify anew; protected file or stable directory-identity drift within a window refuses. Historical metadata is evidence only. Gateway suspension is not a prerequisite.

Repair-required cases stop this affected report path. Missing/unprotected directories, legacy or missing SOUL, missing/different latest good, legacy sweep candidates, changed source/ABI, managed environment and identity drift require the original maintainers to establish native no-write prerequisites outside this executor. It does not repair, retry, clear UNKNOWN or release a sending reservation.

The inherited Python audit boundary is not an OS sandbox against privileged concurrent renames or arbitrary malicious native extensions. Source/identity checks and repeated readback fail closed on observed drift; no broader security claim is made.

## Reconstruction And Review

Use local Python with -I -B. build_r4.py defaults to comparing the fixed package, with no writes. --materialize creates missing exact outputs only; existing unequal bytes refuse. It never imports report/SDK modules or contacts Hub.

release has exactly 15 files: SPEC, loader, ten old/new modules, HOME binding, unchanged SDK binding and RELEASE. versions/<spec>/ is its exact slice. originals contains the actual current a4b326 five modules and loader. Only _report_pm_no_bootstrap changes among existing report definitions; one private helper/literal is added. Other four modules, original PM helper/binding and original SDK binding are exact R3. R4_REPORT_DELTA.patch and GUARD_RULES.json delimit review.

Gauss reviews source pins/loaded ABI, dynamic snapshot qualification, same-mode chmod accounting, denied repair cases, actual symlink PM/HOME composition and the mechanical publisher delta. COEXISTENCE_DELTA.json/patch and test_coexistence.py isolate the current affected change. The latter starts an independent local writer before guard entry: process creation remains forbidden inside the report guard. Local fixtures do not attest production native acceptance.

## Main Handoff

After independent affected review, Main transports only the fixed R4 files into the same scope with existing protection and verifies SHA/size from both DELIVERY_MANIFEST files. Preserve all R2/R3 packages and failed records. Do not copy SDK source over original SDK. Do not deploy candidate modules into live loose module paths.

Publisher uses the sibling report-native-binding-home-noop-r4/release directly, and originals/operating_report_loader.py for exact old a4b326 loader. The current receipt is REPORT_R4_CURRENT_A4B326_PRODUCTION_PREFLIGHT.json with whole SHA 4dd731ae2ce90591a3d5b25f25735d56864afaa0a842ab0bd65374ca50382b42, not reconstructed guessed bytes. The old descriptor's entire bytes/hash remain bound despite its three-key ABI.

Shortest fixed Main command on Hub, with newDir referring to that Hub scope and physicalpy to the existing physical216 Python:

```sh
"$physicalpy" -I -B "$newDir/report-closure-publication-r4/publish_closure.py" --publish
```

Without --publish/--restore-source it observes only. Publication preserves old control and loader, installs ten objects plus descriptor/active with original schemas, flushes before atomic entry CAS, and uses the original shared entry.lock with bounded lock protocol. All transaction definitions are exact R3. No alternative target CLI exists.

Successful result is SOURCE_PUBLISHED_NOT_SENT, never delivery success. Main may then use its existing separately authorized no-send native preflight:

```sh
"$physicalpy" -I -B "$newDir/report-native-binding-home-noop-r4/preflight_report_sender_r4.py"
```

This has real bounded native PM lock/lease and same-mode HOME chmod effects, not a pure read-only operation. It has no send entry point. Do not execute it here as local production evidence.

On failure/unknown preserve output and original first failure; do not blindly retry publication. Explicit source-only restore, when Main chooses it:

```sh
"$physicalpy" -I -B "$newDir/report-closure-publication-r4/publish_closure.py" --restore-source
```

The exact R3 same-intent complete-preimage qualification permits source-only restoration after missing result or UNKNOWN, without manufacturing success. Qualification precedes restore initialization; prior failed restore evidence is retained. Replays reconcile without another mutation. It never retries a send or releases reservation/UNKNOWN/report seal/revision/delivery state.
