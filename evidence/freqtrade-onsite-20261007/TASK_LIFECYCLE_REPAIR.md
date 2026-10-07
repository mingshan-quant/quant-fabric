# Task lifecycle repair, 2026-10-07

Scope: original Freqtrade maintenance; no new research allocation or economic result.

The original API projected a successful startup-governance result at canonical commit5984. A lease renewal using a pre-result snapshot subsequently projected running at5985. Cleanup at5987 preserved completed but not the accepted result identity/fence. The monitor therefore correctly refused to qualify Worker138.

The new API serializes fresh canonical read, decision and projection in renewal, result intake and residual-current-task cleanup under the existing task_claim.lock. Cleanup re-reads the worker/task after acquiring the lock, preventing duplicate release and stale-identity actions. Admission and result fences are not relaxed. The earlier versioned-installer heuristic guard is included.

Source SHA256: 41702f5c628ea7e0a83c9a26ed2d0662a454952c99b7e59959c96028e4ff7a94.

Repository regression command:

```sh
python3 -B -m unittest -q tests.test_task_lifecycle_serialization tests.test_active_install_recovery tests.test_worker_evidence_outbox_sidecars
```

38 tests passed in2.794s on Mac. The initial isolated installer test fixture lacked the new lock/state globals; that NameError was fixed in the fixture using a temporary real flock and fresh worker-state provider, without weakening its original eight assertions. The lifecycle suite has17 tests, including real process contention, old unlocked counterexamples, exception unlock, stale/different identity, terminal field preservation and installer409 rejection. Synthetic tests never touch the Hub or a real result ledger.

Independent source/binding review: independent-api-guard-binding-r3-review.json, SHA256049ed527868e98ff7e2004a07245b2872be1df1604e87e917e3b016243fc2375. It qualifies exact code and narrow Owner-authorized maintenance compatibility, NOT Hermes/Registry acceptance, live trading, economic qualification, or production adoption.

The complete candidate binds both API source pins and four actual launcher consumers. Manifest11251cd972d47cbb1cb331aabd11626912e0883f065182a082feb78c95a9257c; ownere52f802b83a40fc79d4a254ef6ae79405d1cc5d3214c2370bc1773da2135580e. Research migration scope f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3 is unchanged. Frozen R2 and intermediate unadopted candidates are retained.

Production deployment, stable health and original-result correction require separate exact receipts. At this record's creation those actions are NOT complete. Old production APIa97a5d15605b413637b4363f03fa562449ae22505aaa97b8ae810755acadb167 remains. The earlier18:20:58-18:25:08 API disruption and qualified rollback remain part of the history.

The accepted governance5984 may only receive an append-only, transactionally guarded projection correction. The original installer409 result was never accepted and is NOT covered. No governance rerun or evidence inflation is permitted.

Originals, candidate closure, recovery tool and independent reviews are in the same relative maintenance directory on Mac and Hub:

`04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007/`

Follow the later deployment/correction receipts and STAGE_RETURN, not this candidate checkpoint, for actual adoption. Main remains onsite integrator; Cloud retains its separate Backtesting/core/cashflow implementation surface.
