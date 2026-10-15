# Same R4 Affected Review

Current spec: 63a2b4d6a95b57566a796af6d856db538919aea5fc353873a7c86d401af02ce2.
Current entry: 951e4afabc86e6489ee93a5f45838c7b3e619e3efe0551497a998a6a8b69aa5b.
Current production preimage remains a4b326; initial R4 was never deployed here.

Initial complete source and publisher deliveries are retained as initial-r4-snapshot.tar in each existing R4 package. COEXISTENCE_DELTA.json binds both archive SHA/size and verifies every original manifest member. Initial version slice is also retained, superseded and not the publisher target.

Read COEXISTENCE_DELTA.patch first: only directory mtime/size/nlink/ctime equality is removed from the HOME helper. Directory dev/inode/type/owner/group/mode, canonical/no-alias protection and every critical file/source guard stay. The audit function, PM helper, init binding, original8 binding and four other modules are unchanged. No new writer authority, Gateway stop or production operation is introduced.

Run test_coexistence.py with Python -I -B. The writer is an independent local Python process started before guard entry. It creates/updates unrelated runtime/session/log children while the tested process executes actual native no-op initialization functions. Initial archived helper refuses with HOME_NOOP_IDENTITY_DRIFT; current helper accepts the same directory churn. Recorded actual changed fields and stable identities are in COEXISTENCE_VERIFICATION.json. chmod observations disclose real metadata effects without writer attribution.

Countercases still refuse same-process unknown file writes; external config/SOUL/selected-good or SDK source changes; directory inode/mode/alias changes; a newly selected good file; and legacy sweep candidates. Original HOME/PM tests retain network/process denial, first failure, pending-publication, real link, original lock and single-generation lease tests.

The sibling COEXISTENCE_PUBLISHER_DELTA.patch changes only NEW_ID/NEW_ENTRY. Every publisher function definition is exact initial R4; its full R3 transaction comparison and missing-result/UNKNOWN restore cases still pass. Main command and fixed input SHA/path remain unchanged; no new grant gate.

41 local cases pass (13 HOME, six coexistence, 18 publisher, four rebase). This is author verification, not independent acceptance or native production qualification. Gauss review remains pending via Main; no matching Gauss task was available in the current app task inventory, and no substitute task or model call was created.
