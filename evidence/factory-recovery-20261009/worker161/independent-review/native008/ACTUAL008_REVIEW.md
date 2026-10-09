# Actual008 Native Review

Verdict: **ACL diagnostic localized; policy HELD; no native qualification.** No identity inconsistency found in this capture. This is evidence review, not a successful maintenance result or new permission.

## Identity and Single Attempt

Capture `NATIVE008-R2-6681-6685.json`:89069B, SHA256 `a8662da9f563ad08092a78da7f6d6e263c6d619cf942599e5b1f587fd9670ce2`. Embedded raw report:11947B, SHA256 `5b55ea4e25571d29fc0c6661b2f9044061a8b874f548ddbf493eb9b335f2c3ca`; exact UTF-8 bytes match evidence6684 and result details.

R2 dryrun and ingest wire/intents/results match the qualified runner, collector, input and reviews. First failed008 dryrun's four files retain their hashes and original UNKNOWN status. Successful R2 dryrun is not substituted into the failed original. Ingest6681 at13:12:19.181544 BJT binds161 package473f0f7e/sourceb506ef7e and generation `c2142842baee42998a147da0906c84be`.

Within captured6681..6685: one pending ingestion; one claim transaction6683 at13:12:28.623418 (claimed and running are two projections of the same claim); one failed result6685 at13:12:37.885005. Claim `6d28e1b23a8b4339a77a9d64f9248fae`; result `result:efda80ece2398acf4280f733125b33c077f28374e7c073ab47cec9dd185d1187`; task fence is `lease_fence_match`. Hub-reported producer attestations match package/source/generation and raw artifact. This establishes captured lineage, not an all-history uniqueness theorem or native trust acceptance.

## Actual ACL Boundary

`PREFLIGHT_HELD / FIXED_EXECUTABLE_NATIVE_CUSTODY / system_executable_untrusted_write_acl`.

- Object: `C:\WINDOWS\system32\CatRoot`, directory; role `CATALOG_ANCESTOR`, stage `CATALOG_FIRST_READ`, identity read before ACL.
- Native phase `POLICY`, GetSecurityInfo=0, GetAce and SID conversion nonzero; DACL420B/15ACEs. This is a policy rejection after successful native reads, not an API-return failure.
- Owner `S-1-5-18`, owner_trusted=true. First rejected ACE:index0, kind0, flags0, length40, mask2032127 (`0x1f01ff`), matched WRITE bits852310 (`0xd0156`), inherit_only=false.
- SID `S-1-5-80-242729624-280608522-2219052887-3187409060-2225943459`, not truncated. It is absent from the unchanged fixed TRUSTED set; mask intersection matches the fixed WRITE constant. Its account meaning, legitimacy and appropriate trust treatment are not resolved or inferred.
- acl_failure equals acl_observation;16 observations, no diagnostic errors. Unlike007, this identifies the concrete failing ancestor and first-read stage. It does not prove that007 failed on the same object.

## Still Unproved

Query PID/start absent and query_process_started=false. Catalog identity/ACL digest/raw hash/file trust/member trust/final member hash remain null. Native query/content validation, final custody qualification, private channel and login therefore remain unqualified. Outer ingestion confirmation and Hub evidence acceptance do not override the inner failed result; generic retry text is not authorization.

The report says held handles closed, catalog/admin contexts released and no cleanup errors. This is reported cleanup, not OS-global inspection. No terminal-release evidence appears through6685. The captured empty worker heartbeat is13:12:21.511329, BEFORE claim; it proves neither post-result release nor Windows process exit. Main's later terminal-release capture must be a separate addendum without changing this observation.

Only local existing evidence and fixed policy constants were read. No source/production change, trust expansion, task, network/provider call or test rerun. Main owns any Cloud successor handoff and later release evidence.
