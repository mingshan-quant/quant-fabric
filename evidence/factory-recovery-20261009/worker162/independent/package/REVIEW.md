# Worker162 Package and Publisher Review

Verdict: LIMITED GO for the exact package/manifest/publisher only. Original009 caller is HELD with two independently reproduced findings. This package verdict does not authorize009 dryrun or ingest.

## Caller Findings (Separate Scope)

- P2, run_maintenance009.py:33-44: dryrun accepts a non-null canonical_transaction and nonempty post_write_confirmations. The frozen caller returns RETURNED_CONFIRMED, then allows ingest. Counterexample uses the actual frozen parser and runner with transport doubled; it does not claim the real pinned CLI made a write.
- P2, run_maintenance009.py:78-85: ingest checks dryrun result/intent bindings but does not re-read and verify dryrun stdout/stderr. Replacing stdout with an unrelated JSON after a successful dryrun still permits ingest. Original008 R2 already enforced these evidence/side-effect checks; this009 adaptation does not carry them forward.

Reproducer: python3 -B independent009.py. Ten successful test methods mean two bad behaviors reproduced and eight positive/negative controls passed, not ten safety passes. Raw receipts are under inputs/invocation-tests. No real bootstrap, Windows, provider, SSH or network calls occurred.

## Package Findings

No blocking package/publisher findings in this affected scope. Local DELIVERY_INDEX 92af62567776753fe43b751431d797fd6a1195af2d541ed9745fcb610c7443be binds69 files; all independently read and matched. ZIP contains72 distinct safe members,69 unchanged from actual161. Exactly client, custody, private helper changed. Client is version/contract-only adaptation. Private helper equals actual161 bytes with only v9/009 substitutions; historical Cloud003 helper is not substituted. Custody matches independently reviewed R7 SHA652b47eb11873eecab7bd10cb8578b6f7682b79045e3346ca79be6a0f7e85951.

Manifest hashes and sizes match every ZIP member; package_hash and zip_sha256 match actual ZIP. Manifest differences are the expected ten identity/version/file fields. Unique009 input is observability-only with exact typed no-model/read-only/no-trading/no-live/no-deploy flags and inherited four bootstrap pins.

Publisher, common and collector are AST-equivalent to independently reviewed161 after enumerated identity substitutions. Publisher retains publication/control locks, preimages, canonical comparisons, independent package review binding and terminal PUBLISHED_PENDING_NATIVE_ACTIVATION. It does not activate research, grant resources, dispatch a task or sign Hermes/Registry. Existing161 publisher/collector scope is reused, not represented as a newly performed full suite. Pool009 is a separate functional addition: the actual pure pinned gate executes in local fixtures, under the shared009 lock before durable intent. WAIT does not call transport or consume intent; sample/generation/caller drift, duplicate and UNKNOWN controls pass. Collector raw evidence and wrong-row exclusion control passes.

## Allowed and Unproved

Main may use only the fixed package/publisher under its existing maintenance authority and on-host guards. Run nonoptimized Python; fresh canonical161 idle generation, original161 preimage hashes, review hash and shared locks remain required. No intent clearing,008 replay or UNKNOWN retry. Main-exclusive task issuance is a stated operational constraint, not proof of global task_id atomicity against arbitrary CLI writers.

Actual Windows native LookupAccountSidW mapping, CatRoot same-handle ACL compatibility, catalog/member trust,162 activation,009 claim/query/cleanup and private-channel qualification remain unproved by this review. The source review is reused without broad re-execution. Hub transport is not independently certified here. Fees/research/Hermes/Registry remain outside scope. Reviewer did not author R7 or162; prior159 packaging authorship is disclosed.
