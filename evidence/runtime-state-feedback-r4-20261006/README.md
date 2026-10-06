Same original Source24 task, narrow r4 review candidate. Frozen r3 remains unchanged.

Two implementation changes only:
- state_feedback.immutable_witness uses `git log -2 --full-history` on the exact state path. The original 100-byte bound can hold two 40-character commit IDs; two events suffice to reject mutation. Default history incorrectly hid a side-branch edit and restoration after a merge. A branch modifying only unrelated paths remains valid. Unique creation, parent absence, original bytes/time/control binding and pending/UNKNOWN response recovery code are unchanged.
- readonly_sources.public_json preserves dictionary program IDs. Missing explicit ID uses the key; equal explicit ID is accepted. A conflicting, null or nonstring explicit ID rejects the source, producing UNKNOWN/gap without renaming. Invalid keyed identities/entries reject. Public-field filtering and legacy list behavior remain.

Candidate mapping: replace ONLY these two r3 modules with these r4 bytes in the originally qualified mapping. Retain the five other r3 runtime modules and exact r2 projector listed in source-index.json. The four-role readonly child directory must be constructed afresh with the revised readonly_sources SHA; never edit frozen r3 or live installed sources. Parent feedback source binding must use the revised state_feedback SHA. Original integrator handles real binding/CAS/restore and independent qualification. No candidate signature, grant or production adoption is supplied.

The new test uses the fixed r3 test helpers as fixtures, not its test suite. Run only the named new cases; verification.json records actual invocations and the preserved initial fixture assertion failure. No old16/older suite rerun. Existing UNKNOWN response recovery logic is byte-identical outside the one history command.

Actual-site limitation: parent reports WAL-format2 DB with no WAL/SHM; r3/r4 correctly produce canonical UNKNOWN before SQL. JSON worker/program/supply and four original service observations still yield OBSERVED_WITH_GAPS, independently tested. Actual SQLITE_READONLY_DIRECTORY is not repaired or claimed fixed. No immutable flag, writable directory, sidecar creation, DB copy or permission widening.

This delivery is engineering_custody_only. No Provider/Worker, production/Root/queue write, 001/002, signature or resource action. Financial HELD and historical UNKNOWN fees remain. The restored engineering material preflight successor awaits its precise cancelled-message context; this package does not guess that contract.
