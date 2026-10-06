# R7 Incremental Independent Review

Decision: **NARROW_TECHNICAL_GO_TWO_REPAIRS_AND_AFFECTED_TOOLING**.
Both original counterexamples are closed for this fixed R7 payload. No new
blocking finding was found within the changed construction/CAS tools and their
affected snapshot, observer-validation, recovery and inverse paths. This is not
deployment authorization, Hermes signature, Registry/grant or production_ACCEPTED.

## Fixed Scope And Custody

Payload `a242c9425e1fd44f453f6cf1c73b6c91ce062f0c`; nine payload files / 61615 bytes
all match manifest sizes and hashes. Manifest SHA:
`329c8a6a9844e201d4c8b9698465fe920b0cad8d70782fa0ea834dd410170dce`.
Metadata prefix `d72eeb7...` is user-supplied, not Git-verified by this reviewer.
Both local metadata hashes are retained in evidence.json.

The adjacent unchanged observer_patch matches its indexed full bytes. Reused six
external sources and two original helpers match fixed source-index pins. All four
old independent-review files still match their aa821a-indexed hashes; they were
not edited or reexecuted as a suite. Only prepare_images.py and state_transaction.py
changed. Source diff and relevant line-numbered code were read, not runtime roles
requalified. No original 20-case or author's new 11-case suite was run.

## Original Findings Disposition

**R6-IR-01 closed for R7.** At state_transaction.py:87-96, current_base retains
the exact bytes from one checked snapshot. At lines 235-239 the fixed BASE state
and those same bytes form the journal preimage and backup. A new observation can
reject but cannot authorize a replacement baseline. Lines 244-245 recheck all
targets and history before PREPARED; the immediate per-target CAS remains at 258.

The original scheduled replacement immediately after current_base returns now
raises `VERIFIED_BASE_CHANGED:10_scripts/hub_github_delivery.py`, with zero
installer atomic calls, no new journal, no runtime namespace and newer bytes
preserved. A later replacement during the final backup step is likewise rejected
before PREPARED/target writes; all backups contain the verified original bytes.
The new snapshot reader rejects a mutation scheduled during read_bytes with
SNAPSHOT_CHANGED rather than combining old metadata and new content.

**R6-IR-02 closed for R7.** At prepare_images.py:26-32 the adjacent original
observer patch tool is pinned before execution. Lines 74-80 derive the required
hook from actual release/parent-launch bytes, require it exactly once, restore
and SHA-check the entire original observer body, and compare the exact patch.
The copied OLD_HOOK was also compared to the byte-pinned original installer.FUNCTION.

The original input of one extra release newline plus only its updated image pin
now raises EXACT_OBSERVER_LAUNCH_GRAPH before writes. A changed parent launcher
with a stale observer pin is refused too. An appended edit outside the hook,
even with an updated observer image pin, raises EXACT_ORIGINAL_OBSERVER_BODY.
Correctly regenerating the observer for a semantically identical release with
different JSON bytes still validates and commits on the synthetic root.

Original R6 findings/HOLD remain valid historical decisions for R6. The fixed
aa821a review chain is superseded only for these two repaired R7 issues; it is
not retrospectively changed to R6 approval. result.json records both dispositions.

## Incremental Verification

Eight bounded scenarios executed once using this reviewer's previous frozen
synthetic fixture, switched to the exact R7 tools. The fixture substitutes only
synthetic baseline/history and local reader-entry pins; candidate files remain
unchanged. Original atomic helper and both original lock implementations are used.

1. Original late-baseline receiver race: refused, changed bytes preserved.
2. Original stale-release/observer input: refused before writes.
3. Backup-window late race: refused by whole-target pre-PREPARED check.
4. Mutation during the new snapshot read: refused.
5. Affected observer checks: stale parent-launch binding and unrelated body edit refused.
6. Positive construction and coherent observer regeneration: accepted. Same inputs
   produce identical 16 images in R6/R7; the 12 normal runtime sources plus release
   and observer match the frozen public graph at the proposed root.
7. Normal install, COMMITTED recover and inverse: valid preimages/backups; new inverse
   commits; original history and forward journal preserved; both committed recoveries
   leave complete file bytes/owner/mode snapshots unchanged.
8. Clean pre-replace synthetic interruption: unknown current receiver causes recovery
   to reject without writes. After test-only restoration of that synthetic baseline,
   recognized recovery succeeds and restores the old core bytes.

evidence.json retains outcomes. Reproduce from this directory:
`python3 -B verify_increment.py`. Temporary synthetic roots are created only here
and removed afterward. Final readback rechecked all payloads and the old review
hashes; no candidate/source modifications or leftover synthetic directories.

## Remaining Boundaries

Advisory locks and snapshot checks are not atomic exclusion of a hostile writer
between the final check and rename. This explicit limitation is not the original
silent-baseline-adoption bug: that counterexample is now rejected. Retain the
applicable writer/ownership boundary and fresh locks/baseline at onsite adoption.

No Hub, secret, QQ, Git, Model, trading, parent.prepare, receiver.run, observer.main,
actual child/filter or complete 45s/50s chain was invoked. R6 actual parent6759 /
readerc0b74 pure-construction PASS stays construction-only; it does not certify R7
runtime launch or timing. No actual power loss/SIGKILL-inside-atomic test or general
inverse crash sweep is claimed. No deployment or formal consumption/resource stage
was advanced by this review; main retains the onsite qualification/adoption decisions.
