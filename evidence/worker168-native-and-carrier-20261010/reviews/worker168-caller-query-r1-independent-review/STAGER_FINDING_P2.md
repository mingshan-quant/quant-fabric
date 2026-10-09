# P2: Preimage And Intent Directory Entries Are Not Durable Before Replacement

Examined source: `../stage_D168_query.py`, SHA256 `8defc1ee66b768c497c891ced0f37bc430c3cc97d389ae3ea8de85746598e602`.
Affected source lines: 56-66 and 69. Exact preserved source: `STAGER_EXAMINED.py`.

Before the first destructive `os.replace`, the code fsyncs only the old caller file, old review file, intent file and new caller temporary file. It does not fsync `query-r1-preimage` or the parent directory that contains this newly created backup directory. The parent-directory fsync after both replacements does not durably establish the contents of the backup subdirectory before the first replacement. `result.json` also lacks its directory fsync before reporting completion.

Counterexample: `review_stage.py:test_05_preimage_and_intent_directory_durable_before_first_replace` fails. Its fsync trace before the first replace is exactly:

1. `query-r1-preimage/d_once.py`
2. `query-r1-preimage/REVIEW.json`
3. `query-r1-preimage/intent.json`
4. `d_once.py.query-r1.new`

A crash/power-loss persistence outcome may therefore retain a replacement without the intended durable recovery directory entries. The demonstrated failure is the missing persistence ordering, not an actual power-loss experiment. Process interruption alone remains fail-closed and passed its separate fixture.

Required change belongs to Main: establish the backup/intent directory and parent-directory durability before replacing either file, and durably record the completion result before reporting it. Keep the original lock, preimage CAS, no-prior-attempt checks and UNKNOWN/no-retry semantics. Reviewer did not change this source.

Four other stager tests passed. Frozen query author replay 13/13 and independent query tests 7/7 passed. The query source itself has no blocking finding in this scope. Combined consumer receipt is withheld pending this stager repair; no future diagnostic receipt is required.
