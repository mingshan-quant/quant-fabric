# Independent narrow recovery review R2

Completed UTC: 2026-10-02T18:59:13Z.
Role: independent limited technical reviewer; no implementation ownership.
Root: `/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/main-docs`.
Scope: latest receipt-preimage/journal recovery changes and transaction nonce in `deploy/hub_github/install.py`, corresponding bounded installer tests, original recovery counterexamples, legacy `/1` compatibility, and third-party receipt CAS rejection. No broader PR/global audit.

## Findings and verdict

**No blocking finding in the latest narrow diff. GO -- limited technical verdict for the tested `/2` recovery fix, nonce safety, and qualified `/1` compatibility.** Independent latest repository suite: **7 tests PASS**. Independent supplemental checks: **9 tests PASS**. Source SHA-256 identities were verified before and after both final test runs and remained stable.

The initial report's stale-receipt counterexample is corrected for new `/2` transactions: both ordinary Exception rollback and post-receipt hard-stop/PREPARED recovery restore the exact previous receipt alongside receiver/observer/config, including the previous receipt's mode, and the actual installed hook subsequently invokes its mocked child runner again. Same-byte retry after an already committed upgrade also restores the previous working binding without altering its COMMITTED journal.

This is not Hermes signature, Registry consumption, canonical/root approval, production deployment/adoption, remote delivery acceptance, or economic evidence. Production unchanged is the user's statement, not a live inspection; this reviewer performed no production access or deployment.

## Exact final identities

| File | SHA-256 |
| --- | --- |
| `deploy/hub_github/install.py` | `17c0c87117fda353f0b86f18d912c9b2d40b84bba7b21f4d04f02ed9a366d8c2` |
| `tests/test_hub_github_install.py` | `4c87caf54b074f1f7e094666c94401dd89728be8e88defcdd56df6540dc1ce82` |
| `tools/hub_github_delivery.py` | `e3f17ebaf956fb9257716117b5630f96403cfdd5617ab26917dfc3725b89fda4` |
| `tests/test_hub_github_delivery.py` | `d3a5c1870078ae63e1deedf24429382e945460dfc81f7ee7c4d7fbd2a204cdf9` |

The delivery script/test identities match the initial review; no delivery-suite rerun is claimed in R2. Initial installer comparison bytes were obtained only from the already local object `290b0b8ac468702343aa8d0246984c8b76ca1c4a`, not fetched and not asserted to be a live production preimage.

Initial report `cache-ref-independent-review.md` retained unchanged, SHA-256:
`98f830b629a4c5e80e202aea269b933106142b4fa54ff4abd2159aec30a13fd9`.
Its original limited GO and historical counterexample remain intact; R2 adds new evidence, not a retrospective rewrite.

## Narrow source review

- `install.py:138`: transaction identity incorporates `os.urandom(16)`. This gives each attempt a fresh installation journal identity, including same-byte reinstall; it does not change receiver bytes, delivery identity, manifest identity, custody/economic semantics, or the fixed target scope. The nonce prevents practical accidental reuse of a previous COMMITTED journal referenced by the restored receipt.
- `install.py:153-164`: receipt is the fourth fixed `/2` target. Its exact prior bytes and mode are captured, its content-addressed preimage is persisted, and its new content hash is included in PREPARED before activation. Symlink receipt is rejected.
- `install.py:166-179`: receipt replacement is inside the same rollback-managed target loop. Exception rollback restores only targets still equal to this attempt's written bytes, preserving third-party changes rather than overwriting them. This is sequential file recovery with atomic individual file replacements, not a filesystem-wide atomic transaction.
- `install.py:196-201`: `/2` requires exactly receiver, observer, config, and receipt. `/1` requires exactly the original three targets. Unknown schemas, missing receipt in `/2`, extra/duplicate targets, and four-target `/1` are rejected in the independently checked cases.
- `install.py:202-218`: recover validates every current target against new/preimage hash and verifies all available backup hashes before any restoration. A third-party receipt therefore rejects the entire recovery without partial writes to the other three targets or journal.
- `install.py:219-226`: recover restores recorded bytes/modes (or original absence) and records RECOVERED_ROLLBACK. The hook resumes only through the previous receipt's retained COMMITTED transaction and matching restored receiver/config hashes.
- Existing observer/receiver CAS, config conflict, lock, hook payload flags, and COMMITTED gate are unchanged. The diff against the initial reviewed installer is confined to nonce, receipt capture/target inclusion, receipt activation placement, and schema-specific allowed target sets.

## Independent offline evidence

Python 3.13.3; Git 2.49.0; macOS. Execution envelope:

```sh
env PYTHONDONTWRITEBYTECODE=1 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
  GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null \
  sandbox-exec -p '(version 1) (allow default) (deny network*) (deny file-write*) (allow file-write* (subpath "/private/var/folders") (subpath "/private/tmp") (literal "/dev/null"))' \
  python3 -B -m unittest discover -s tests -p test_hub_github_install.py -v
```

Final suite was loaded with that exact filename pattern through unittest's loader from stdin, with pre/post source-hash checks. Supplemental tests likewise ran from stdin under the same envelope; no persistent test-file edits. Only isolated temporary fixture writes were allowed during execution. Network denied by OS sandbox; no SSH invocation, credential inspection, external message, remote Git operation, or real observer/receiver service execution.

Raw final summaries:

```text
Latest repository installer suite: Ran 7 tests in 0.054s; OK; exit 0.
SOURCE_IDENTITIES_STABLE True
Final independent supplemental suite: Ran 9 tests in 0.082s; OK; exit 0.
SOURCE_IDENTITIES_STABLE True
```

Supplemental checks, all independently PASS:

1. Original ordinary-failure counterexample: install old receiver; attempt changed receiver; inject OSError before COMMITTED journal persistence after receipt replacement. Exact old receipt, receiver, observer, config bytes/modes restore; real installed hook returns COMPLETED and calls mocked runner once.
2. Original crash counterexample: inject KeyboardInterrupt immediately after receipt write. New transaction remains PREPARED, hook refuses child execution. `/2` recover restores exact bytes/modes, including receipt mode 0640; hook resumes. Repeated recovery returns NO_PENDING_INSTALL_RECOVERY.
3. Same-byte Exception retry after a completed upgrade: fresh attempt ID differs; previous COMMITTED journal bytes remain unchanged; exact previous targets/receipt/modes restore and hook runs again.
4. Same-byte hard-stop retry after a completed upgrade: fresh PREPARED journal does not overwrite the old COMMITTED journal; recover restores exact previous binding and hook runs again.
5. Replace receipt with third-party bytes after the crash: RECOVERY_CAS_MISMATCH; receiver/observer/config/receipt bytes and modes and journal bytes all remain unchanged.
6. Corrupt recorded receipt preimage: RECOVERY_PREIMAGE_MISMATCH before any target or journal write; current targets remain unchanged.
7. Unknown schema, four-target `/1`, missing receipt in `/2`, and duplicate/extra target: schema/target rejection with no target/journal mutation by recover.
8. Generate genuine three-target `/1` PREPARED journal using the original installer loaded from a local Git object; crash initial installation after observer write. Latest recover restores original observer, removes originally absent receiver/config, and deliberately leaves out-of-journal receipt sentinel untouched.
9. Generate genuine `/1` upgrade PREPARED journal with a crash before receipt replacement. Latest recover restores original targets and untouched original receipt; real hook resumes through the original COMMITTED binding.

The hook itself executed in temporary fixtures; only its child runner was mocked with required `production_execution=false` and `economic_evidence_created=false`. These tests do not prove a live GitHub/SSH child or production cycle.

## Qualifications and historical failures

- `/1` compatibility preserves original three-target semantics, not retroactive receipt recovery. A legacy journal with no receipt preimage cannot reconstruct a binding lost in an old post-receipt crash. Initial report's legacy failure evidence remains valid; do not advertise `/1` as upgraded four-target recovery.
- Third-party CAS rejection is intentional fail-closed protection, not a promise to recover service despite independent edits. It requires reconciliation under the existing authorized owner/lock; it does not grant overwrite permission.
- COMMITTED transactions are not undone by `recover()`; explicit CAS reverse-install remains the rollback path for a successfully committed upgrade. Preserve historical journals, delivery/custody evidence, and non-file effects.
- Recovery qualification covers the tested local fault boundaries with valid retained backups, writable filesystem, and cooperating exclusion lock. Arbitrary storage failure, a crash during recovery itself, noncooperating writers, live identities, and production acceptance are not certified.
- Parent-reported initial test payload omitted mandatory false flags and was correctly rejected; preserve it as a Builder fixture mistake, not a production implementation bug. The reviewer did not reproduce that parent's failed command. Latest fixture includes the required flags and independently passes.
- An earlier exploratory reviewer run during the nonce update had two failures in an old probe expecting deterministic transaction reuse (OSError not raised at its old journal path; receipt comparison used the wrong journal). These are superseded probe assumptions, not a reproduced latest implementation defect. The final nine checks locate the fresh attempt journal and require preserved previous COMMITTED identity; all pass. No stale exploratory result is promoted into final acceptance.

## Write boundary

Only this NEW R2 report was persistently created by the reviewer. Initial report preserved unchanged. No source/test/config edits, commit, network/SSH, production mutation, deployment, or external communication. Historical memory used only for safety/phase orientation; reviewed source identities and final test outcomes verified in this turn.
