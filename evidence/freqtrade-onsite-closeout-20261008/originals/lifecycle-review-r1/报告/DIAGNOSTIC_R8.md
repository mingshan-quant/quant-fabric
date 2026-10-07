# R8 Trusted Configured Outbox Correction

Date: 2026-10-08, Asia/Shanghai. Independent affected-source review only.

**Decision: QUALIFIED_R8_CONFIGURED_OUTBOX_SOURCE_ONLY. No blocking finding in this exact correction.** This is distinct from R7's diagnostic-only source and the reported withdrawn143 package. No version/package/publication/production qualification is issued here.

## Exact Receipt

Module SHA256 **`00f9f9137ec94c8da912fb0908ae0c69e6644d2ee383ce0ad1d3b4cb891774c0`**.

Author tests SHA256 **`9c07096aa0df13d0818f11cd680c5cad43a2c4c89cba4009aeb7fcdce6403db5`**.

Independently read these two source files and matched the complete hashes before executing fixtures; hashes matched again afterwards. The following original142 ZIP dependencies were independently read and are exactly byte-equal to the current local modules:

- observation **`41d1f36736a854ad7bedeb3537a04395035409cf7cda635d07e02639910c8f90`**;
- staged upgrade **`a03a98aedae0eba3aad627a8ebaa5364839fcc084a4615133310b0142de745fc`**.

Helper remains **`2175dad24c8d4f2995e9ce844618459f9d09e3baa861d186a56356b3fe34bdbe`**. Baseline maintenance read from142 ZIP is **`cda9e403cfafff65607ee768847ef34a4742f991b62f94e0f816e6c9240ac29e`**. This is a member-source binding check, not renewed qualification of the whole142 ZIP or its onsite process.

## Source Proof And Authorized Boundary

At module87-91, `_configured_worker_path` is AST-identical to the nested `configured_path` in original142 observation `_outbox_inventory`, after changing only the function name. The exact original nested function was also compiled in isolation for comparison fixtures. Windows absolute paths avoid process abspath; relative paths use process cwd, then the same staged `_windows_path` validates their Windows spelling. It does not resolve away junctions/symlinks before plain validation.

At module122-128 the handler reads **Worker-owned** `outbox_dir` and `result_outbox_dir`, requires **result == configured / "results"**, and requires fixed **`C:\quant-fabric\workers\local-01`** to be a **strict ancestor** of the result path. This is a PureWindowsPath parent-membership check, not a string-prefix check. Other node/drive/outside paths and root-equality are not admitted. Only after these checks is the result converted by staged `_local_path`; custody `_plain` checks the selected path and every existing ancestor before `_holds`.

The removed node_root/outbox equality was accidental coupling to one default launch layout. The new semantics are justified by the Owner's explicitly bounded correction and the original Worker-owned configuration semantics, **not by accepting an arbitrary path from a task**. Configured node/work/release descendants are allowed only under the original node namespace, with the exact configured/results pair and plain checks. No path discovery or alternate-directory fallback is added. No Worker config/default, active release policy, host launch behavior or filesystem content is changed by this correction.

Independent whole-module AST proof against142: remove only the new staged import, PureWindowsPath import member and parser function, then replace only the five configured-outbox statements by the original three outbox statements. The entire remaining AST equals142 maintenance. Native node, task prefix/options, fixed work ROOT, current_task/current claim/nonempty claim+lease/current generation, holds-first validation, fixed original held identity and raw bytes, active release `__file__`, `source_hash`/current Worker source, exact pointer preimage, migration/history and post-write recovery all remain unchanged. 35 fixed codes and9 exact error categories remain. R7 categorical fields are not included in this new branch.

Task options remain unchanged; task-supplied path/outbox/result/work/config fields are rejected before claim/path parsing. Credentials and arbitrary path/error text do not become diagnostics. Parser ValueErrors are mapped to the existing generic failure/category rather than exporting their message. The new parser dependency is the byte-identical142 staged module; no installer or staged execution is called.

## Executed Tests

**Author9/9 + independent12/12 PASS**, zero failures/errors/skips, exit0. All five watched source/test identities stable; original002 SHA stable. The independent suite contains these focused proofs/counterexamples:

1. Parser AST identity to original142 `_outbox_inventory`.
2. Absolute Windows spellings and case/separator semantics; UNC/device prefixes, absolute traversal, ADS, reserved name, trailing-dot and control-character rejection with no abspath fallback.
3. Relative Windows paths under a bounded `ntpath` cwd model, including parent/root-relative forms; results exactly agree with original142 parser. Namespace rejection is separately checked before filesystem conversion/access.
4. Mismatched or unrelated result directory, descendant-of-results, local-02, prefix lookalike local-010, D drive, outside namespace and namespace root-equality all reject before `_local_path`/holds; fixture bytes unchanged.
5. Trusted configured node/work/release descendant pairs accepted using the **real new parser**, with filesystem conversion mapped only into review fixtures.
6. Real local symlink ancestor rejected by actual custody `_plain` before holds/pointer.
7. Windows reparse `st_file_attributes=0x400` model rejected before holds.
8. Wrong task/claim/empty lease/stale generation/current_task rejected before parser access.
9. Task-path injection rejected before parser access.
10. Unknown ValueError/CustodyError message and arbitrary exception subclass name not reflected; hex synthetic credential not leaked.
11. Configured work-local outbox containing an original-identity held result: inspect preserves pointer and **every outbox fixture byte**; exact compact preserves every pending/raw/marker byte and full original pointer archive/history, exports only credential SET, never settles/deletes outbox.
12. Complete unaffected-module AST equality to142 and unchanged finite diagnostic sets.

Author runtime fixtures map Windows paths into local review fixtures; independent parser tests use real PureWindowsPath/staged validation, and positive real-parser handler cases map only the filesystem boundary. The Windows cwd/reparse-attribute cases are explicit models; actual Windows Path/cwd/ACL/junction kernel behavior and onsite source loading are **not newly executed here**. POSIX symlink rejection was actually exercised. No whole Worker/API import, full helper42 rerun, repository-wide discovery or full Hub/Worker library rescan.

## Historical Failure And Next-State Limits

Original002 full SHA independently matched again: **`74d801eb665b7e2e08711b8daec9da022440d98227e8e0b798f5dd2a015423e3`**. It remains `FAILED/MAINTENANCE_HELD`, stage VALIDATING_FIXED_WORK_AND_OUTBOX, code original_outbox_directory_required, no before_sha. It is not a claim/permission failure. Canonical6124/6125 are provided chain identifiers, not ledger reads by this reviewer. Source correction does not rewrite002 or retrospectively diagnose original140 generic failure.

This exact module can proceed as a controlled new immutable candidate for the original Root ordinary-engineering maintenance route. A new version/source/package and any separately authorized new maintenance003 attempt require their own source/deployment/result bindings. No package generation/publication, Windows operation, new task, retry001/002 or readback success is asserted here. In particular, successful fixtures do not prove the onsite outbox contains the originals; actual held/source/preimage checks remain in force when a legitimate attempt runs.

No new paid/economics/SDK/resource/Root policy authority; no Freqtrade reinstall, research admission, result settlement, Hermes signature or Registry acceptance. No P1 blocker found in this affected source, but production/actual-maintenance acceptance remains outside this report.

## Retained Evidence

Harness: `../反例/diagnostic_r8_review.py`.

Results: `outbox-r8-results.json`; logs: `outbox-r8-author-9.log`, `outbox-r8-independent.log`. New evidence files use exclusive creation. Every R1-R7 report, historical failure and harness failure remains unchanged; no new harness failure in this run. Initial read-only lookup named a non-existent staged_install filename; no execution/write occurred, and actual dependency staged_upgrade was then read directly.

Only writes under originalreview 报告/反例. Python audit forbids network/process execution and writes outside those directories. No SSH/SCP/FTP/Windows/API/Cloudcost/author-source/config/production writes or external messaging by this reviewer.
