# Historical parent readonly observation R3

One candidate replacement: `candidate/research_development_supply.py`, based on frozen R2 payload `9b537e3e6a246f6c2cd40f5377cdc72affa83996`. Publication R2 remains unchanged at that commit.

The explicit disabled historical parent uses the installed controller's `observed_program_evidence` instead of `program_runtime`. The original API validates program contract and canonical rows, claims, Worker identity, received body and native custody without selecting current work. Every relevant task's latest canonical row must be terminal; unknown/missing or in-flight status rejects. Selection is `HISTORICAL_OBSERVATION_ONLY` and `execution_eligible=false`.

No controller change, fake now, expiry rewrite, dispatch, Root/Registry/source signature or fee ledger change. Actual latest predecessor/CAS remains separate. Existing source rechecks and claim/evidence/lineage guards remain.

Run from this directory: `python -I -B tests/test_historical_observation.py`.

14 tests pass, Cloud CPython3.12.14. Exact installed controller 962cb523 and readonly canonical SQLite/claim/body checks are real. Rows and pure economic arithmetic/native capsule/review doubles are synthetic. Existing cashflow15 tests are reused, not rerun. Two fixture errors are preserved (missing SQLite directory, missing review double); attempt03 passed12, attempt04 passed14 after context/default-path assertions.

Main reported real readonly Hub observation using this existing API and candidate cashflow/contract: exit0, 242-trade parent, 12.748s. Cloud did not execute those private originals; Main's fixed result index is pending. Candidate loading, independent qualification and formal resource/source acceptance remain separate.
