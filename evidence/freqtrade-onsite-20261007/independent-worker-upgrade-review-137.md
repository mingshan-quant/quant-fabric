# Worker137 Independent Review

**HELD: `code_only_publish_qualified=false`.** Exact frozen package81a769.../manifeste84839.../source8e76b6... verified. No publication or production change performed.

## W137-R1: Default Relative Outbox Replay Is Lost

`local_worker_client.py:2372` rejects nonabsolute `queued_file`. Existing default `./outbox` (688-689) and unchanged queue writer (2289-2297) produce relative values. Independent execution of the frozen ZIP's actual queue and flush methods produced `outbox/evidence/original-task_1791352800_original-receipt.json`; two flushes made **zero upload calls**, with metadata and original receipt unchanged. Legitimate pending evidence is silently stranded.

Repair only the valid relative-path compatibility while retaining containment, sidecar-name, symlink/reparse and original claim guards. Test the real queue->flush path for failure preservation, successful exact-claim upload and replay noop. No old evidence rewrite or forced claim settlement.

## Verified

-23 collector +12 sidecar +18 pure binding +3 packaged policy +3 existing handler tests: **59/59 passed**. Author sidecar fixtures use absolute paths and miss the regression. Independent replay counterexample confirms it.
-38 ZIP entries/1281886 bytes; no unsafe paths, duplicate/case-colliding names or symlink entries; every member matches manifest. Relative to136: only client changed; four files added; none removed.
- Original request and17213-byte receipt preserved exactly. Collector explicitly labels fresh hashes as observations and loaded facts as historical; no engine/import/pip-check or research switch is claimed.
- Finalizer, result outbox, original verify tail and fee/cashflow methods unchanged. Secret-safety fixtures and original-document key/marker screening passed within stated limits.

Reproduce offline: `python3 -B -I independent-worker137-probe.py`. Harness verifies source equality with frozen ZIP first and rejects actual process/network calls. These are Mac fixtures/extracted methods, not native Windows execution.

Full hashes, exact commands, scope and evidence: `independent-worker-upgrade-review-137.json`. Binding pure-module acceptance is not onsite acceptance; no Hermes/Registry signature.

