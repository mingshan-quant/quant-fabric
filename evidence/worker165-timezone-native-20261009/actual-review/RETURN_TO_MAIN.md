# Worker165 Actual Receipt Verification

Conclusion: R3 SQL repair adoption is verified for this one actual caller execution; the Worker D diagnostic failed. These are separate outcomes. No new dispatch permission is issued.

## Original Evidence

`worker165-D-actual/COLLECT_c830909c1d268619d63bd0f899536921ae0c290e00c31c01d1eef3c38595f80c.json`: 32637 bytes, SHA256 `c830909c1d268619d63bd0f899536921ae0c290e00c31c01d1eef3c38595f80c` verified. Collection at 2026-10-10 00:21:35.938803 BJT, canonical floor/ceiling 6844/6847, `EXACT_INGEST_FOUND`. All nine files in `ATTEMPT_READBACK.json` match their declared byte lengths and hashes. All five captured outbox payloads parse identically to the receipt's payload objects and match their raw projection SHA256.

The declared pre-projection payload digests are not interchangeable with the raw projection hashes. Their embedded declarations agree, but historical pre-projection digest reconstruction remains `NOT_ATTEMPTED_OVERWRITTEN_V8_METADATA_NOT_REVERSIBLE`. This report does not replace that UNKNOWN with a hash-validation claim.

## Actual Sequence (2026-10-10 BJT)

- 00:20:28.272936: dryrun `RETURNED_CONFIRMED`, returncode 0, no canonical transaction/commit, exactly task001 accepted for dryrun, no skips/errors.
- 00:21:10.029422: ingest `RETURNED_CONFIRMED`, returncode 0, original `task_ingestion` commit 6844, `idempotent=false`, one task projection and original post-write confirmation. The pending row is `6844:0`.
- 00:21:27.323402: claim commit 6846; `6846:0` claimed and `6846:1` running share claim `b3a9ec50219443b4b05bf2cec910253f`. They are two lifecycle projections of one claim, not two claims. Exactly one ingestion and one claim ID appear in this bounded receipt, not an all-history uniqueness audit.
- 00:21:31.569985: result `6847:0` failed with summary `D_readonly_bootstrap_held`. Task lifecycle `6847:1` also failed and points to the same result ID/details hash. Its `result_fence_status=lease_fence_match` and producer attestation hash agree with the result.

## Identity and SQL Adoption

- Task remains `qf-worker165-D-readonly-20261009-001`, node `local-01`, Worker `1.1.23.165`, generation `ecc31737e15047e3b30515d6ea3a8657`.
- Pending/claimed/running/failed task payloads retain the exact six-file-reviewed INPUT fields and D descriptor/policy pins. Both intent snapshots, original gate observations and result producer attestation match the reviewed package, source, manifest identity and generation. Result attestation is recorded as `VERIFIED`, `runtime_identity_match=true`, conflicts empty. This is a local verification of the captured Hub record, not fresh Windows interrogation or new cryptographic signing.
- Deployment receipt `SQL_R3_DEPLOYMENT.json` SHA256 `46eeef400d60dac38c70b92dbfa750fdce23ded2403006d2bcc65d3c3cb8e07d` records only caller and REVIEW hashes changed: caller `8b1069e06ab9eed2a5d6b1f23327c101a366b93d8852acfada7745c8fb16d42c`, REVIEW `0dfbe4e7ff77e73f24cd1e313188d04d2abd75f58bf071a0a95880cff5f6b9d6`. Its other five material hashes equal the genuine R3 review.
- Dryrun and ingest intent/result hashes, input hash and stdout/stderr hashes form the same-review chain. Ingest stdout's canonical command/commit hash agrees with the collected pending row and ingestion index. Thus the actual R3 caller passed the former pre-intent SQL failure point and the original CLI accepted the one task. This is adoption/entry closure, not D functional success or a permanent query-performance guarantee; this run has no separate SQL timing in these receipts.
- The deployment receipt reports original lock preserved, no attempt artifacts before replacement and the preimage path. Remote lock inode/backup bytes and CAS implementation were not independently reread in this local-only review. R1 history and prior failures are not rewritten.

## Failure and Limits

Result details contain `exception_class=ValueError`, `engine_started=false`, `admission_issued=false`, `error_text_exported=false`, and empty `failure_reason`. Error code/stage and exception text are not available in this receipt: root cause UNKNOWN. Do not infer a particular policy, path, tzdata, sampler or storage-budget fault.

`reports=[]` and final task `has_evidence=false`: no D sampling report is present. No D allocated total, volume identity, baseline, growth, complete 06:00 window or 2GB compliance is proven. The CLI's `capacity_admission` is Hub filesystem admission, not a Windows D measurement. The generic result `next_action=retry_or_escalate_by_rule` is stored output, not authorization to retry.

Huygens may continue the separately assigned exception-diagnostics work. This verification authorizes no166 release or task001 redispatch. Current live idle/health after failure is not inspected. The checked task input remains no-model/read-only; provider/model attestation identity is UNKNOWN/missing, not a paid-call success. This review made zero network, Provider, Worker, production read/write or fixture-test calls; it only read the bounded local originals and wrote this independent report.
