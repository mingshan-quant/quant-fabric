# Standing Recheck R4: Return to Main

Status: CANDIDATE_COMPLETE / AUTHOR_TESTED / NOT_INDEPENDENTLY_ACCEPTED / NOT_DEPLOYED.

## Fixed Identity

- Base: source/active-reporting_snapshot.py, 71248 bytes, SHA256 1c3f24ab7eb4d45e4371f1744b706fcb5e3a01eef23266cc6535ef816a395dc3. NOT the 68166-byte flat file.
- Candidate: candidate/reporting_snapshot.py, 83750 bytes, SHA256 2504b91f4bf5da726a896371b776943c809b0ba36c5c20e4840e9fcf3d819765.
- Tests: tests/test_standing_recheck.py, SHA256 fb43a4cd9baa4f3f407709c2d72593499cf92988a41ecfa20e870b4f2610e8a4.
- Actual result: tests/RESULT.json, SHA256 bbcf49a7da9d1ad8aa31a24ab4027128d73d759fd32fc844905a29afe6521c14. Full console output: tests/TEST_OUTPUT.txt. Machine-generated delta: candidate/standing-recheck.patch.
- RESULT.json records all received source lengths/hashes, candidate/test/runner identity, sandbox read set and exact positive result. Source bytes remained unchanged during verification.

## Implementation and Actual Tests

Only the standing checker, private helpers and stdlib stat import change. An AST equality test checks every unrelated top-level definition against the active base. No new bus, producer import, observer execution, report generation, shell edit or deployment.

The direct entry remains supported (with/without -B). The new route requires the exact command grammar, one cron job, fixed interpreter/lock/log destination, seven ordered bootstrap arguments, physical regular files and cross-bound bootstrap/profile/owner/entry identities. Bootstrap bytes are pinned to the inspected 4605-byte loader, not just a version/name. Paths must fit the existing run-source/runtime and mission-scoped external RUN-observer-cli-<entry hash> layout. Scope metadata is validated without following unrelated owners/modules.

Reads: cron <=8192B; loader <=16384B (actual 4605B); profile/owner <=131072B (actual 21941B/2917B); entry <=524288B (actual 261294B). Bounded reads include inode/size/time checks, O_NOFOLLOW/O_NONBLOCK and post-read identity checks. Exactly five files are opened on the new success path. No whole-tree validation.

AST checks require the main CLI entry and a non-dormant import/call structure: legacy research_development_supply.observer_candidate, or current research_deterministic_grant.observe guarded by its imported is_current(Path('/opt/quant-fabric')). Obvious dead/nested/shadowed/lambda hooks fail closed. This is static possible-path evidence, NOT proof of runtime gate outcomes or execution.

Run from this directory: python3 -B tests/verify.py

Actual latest run: Python 3.13.3, 44 tests, 0 failures, 0 errors, 1.145457 seconds, exit 0. Python 3.11 syntax was checked; no local Python 3.11 executable was available for an actual runtime test. Tests isolate Path/files under tests/, mock the only subprocess command (systemctl is-active crond), and reject producer imports in checker tests.

Coverage includes exact fresh inputs, legacy direct success, duplicate/extra cron commands and flags, shell interpolation, each changed hash, rebound profile/owner scope, lexical/physical escape, symlinks/FIFO, oversize files, read mutation, dead/rebound hooks, fully rehashed invalid hook, inactive/timed-out daemon, and stale supply remaining STALE_OR_DISABLED with consumer_execution_proven=false and economic_acceptance=false.

The exact old checker AST reproduces Main's successful source/NATIVE_EXACT_CHECKER_REPRO.json: UNKNOWN / CRON_BINDING_CHANGED. The candidate's same-input sandbox result is CONFIGURED_DAEMON_ACTIVE; execution_receipt remains false. Main's first Python 3.6 probe failure in NATIVE_REPRO_ATTEMPT1_FAILURE.json is retained and is NOT described as a success. CAPTURE_CURRENT.json confirms generation=new and the unchanged active base; it is not candidate publication evidence.

## Independent Review / Main Boundary

- Review the fixed candidate and tests, especially strict cron grammar, path/read limits, bootstrap trust anchor, scope cross-binding and AST false positives/negatives.
- This checker intentionally does NOT import or verify all RUN modules, follow unrelated owner entries, execute a hook, establish is_current/hot_lane/dry_run outcomes, prove task receipt, infer grant validity, or refresh supply age. CONFIGURED_DAEMON_ACTIVE is not whole-consumer health or FRESH supply.
- The current loader pin and narrow path/CLI contract are deliberate. A changed loader or unsupported layout must remain UNKNOWN pending scoped review, not be accepted by basename/version alone.
- Main owns any target-venv/native read-only candidate check, non-author acceptance and original closure publication/CAS/lock checks. No author self-signature. No Cloud D, budget, Worker, Hub, cron, repository, historical-report, send, model or trading writes occurred here.
- Local project-root AGENTS.md was absent (read returned ENOENT); the specified main-docs/AGENTS.md and operating boundaries/current state were read. The explicit current delegation governs this isolated write surface. No Owner question is required.

## Main's Additional Read-Only Facts

Read source/ORIGINAL_DAILY_JOB_WINDOW.json: observed 2026-10-11 20:07:28 BJT, job fa3182fe5911 enabled/scheduled, next 2026-10-12 06:05 BJT; original shell 950B/SHA256 841fbe513404eeca743d769ceca2e19e3c55026c1b73b2865cfc64911e9ff5af, modified=false. Read UNAFFECTED_SERVICES_BEFORE.json: observed 20:06:48 BJT, four services active/running, PIDs 606602/606603/6959/6969, all NRestarts=0; available disk 55583473664B. These are Main-supplied pre-publication snapshots, not an after-check or candidate acceptance.

Both source identities were already captured in the fixed RESULT.json. Candidate, test source, result and active-base hashes have now been rechecked unchanged; no rerun or result replacement. Original closure_upgrade and publisher remain untouched; no new publisher, schedule change or early delivery. Fixed candidate is returned for Main's non-author review.
