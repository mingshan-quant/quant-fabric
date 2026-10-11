# Hub commitment cut R2 limited source review

Verdict: LIMITED_READONLY_SOURCE_GO; must_fix=[] for this bounded delta.

Eight independent affected cases passed (0 failures, 0 errors, 0 blocked effects). The original retained-terminal UNKNOWN, final heartbeat and final wire-size counterexamples are preserved in the R1 RETURN and failing logs. The current bytes interface also rejects metadata-plus-LF overflow and post-encoding expiry. No author suite was re-run.

The collector verifies the exact same-directory leaf and three pinned original RUN reader sources, holds the existing claim shared lock, repeats task/node snapshots and source identity checks, encodes the complete output once, and checks10s/5s/heartbeat90 before returning. Retained unbounded terminal rows remain UNKNOWN. main emits the exact bounded bytes plus one LF.

Tests use actual source bodies, temporary original-lock flock and explicit reader task/node facts, wall clocks and BytesIO fixtures. Actual Hub/native query, production files, SQLite, subprocess, Windows and deployment were not exercised. Engineering model activity NOT_ZERO; usage/fee UNKNOWN. Validator network/Provider/DB/actual-child/production0 are separate facts.

This is a canonical partial inventory, not complete per-input append history or externalP/index/all-writer/all11/RAM authority. Local UNKNOWN/STARTED occupation is never released. Installed source/protection and actual retained-record provenance still require original authority. Synchronous I/O and stdout delivery are not hard-interrupt or receipt guarantees; partial/failed/stale output remains unusable. No execution/admission/fullD/native qualification is granted.

Exact sources, results, raw logs and preserved prior failures are listed in the accompanying JSON.
