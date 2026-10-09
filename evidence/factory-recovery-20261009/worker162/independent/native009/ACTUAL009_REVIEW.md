# Actual009 Limited Independent Review

Verdict: **actual task failed; native preflight remains unqualified**. No outer ingestion/terminal success is treated as internal custody success. No redispatch is authorized.

## Verified Identity and Single Claim

- Capture NATIVE009-6696-6703.json: 90024B, SHA25679b9a0a7051912f2a0d1f35654022c66cbc8aaacb7afa7658c4624561d85e370. Raw report:12219B, SHA25647872a87c20f78e08540887262b8922bfbf83b96911f89c94ab7de80bb90dcbc; original UTF-8/CRLF bytes preserved locally.
- Actual callerR2 review08508283, runner22aff844, package review7348616d and original scope/owner/bootstrap/CLI full hashes match the independently qualified identities. Dryrun/ingest original intent/result/stdout/stderr hashes and response manifests match; dryrun has null transaction/no confirmations; ingest confirms6696.
- Worker162, package4b7cafa2, source67524e1c, generation2612ad1ab49e41229eed9eb67e877355. Report SYSTEM tokenS-1-5-18; result attestation has matched runtime identity. Manifest's canonical JSON identity dcec4fe2 is verified separately from raw manifest file SHA d0e90e2e, not confused with it.
- Bounded captured range6696..6703 contains one pending ingestion6696, one claim6699 (claimed/running are two projections of claim e74b30d6532847769fc50ef1988d8822), evidence6700 and one failed result6701 plus matching failed task projection. Result fence is lease_fence_match. This proves the captured single attempt, not absence across all historical ledgers.
- Evidence index, result evidence-upload field and raw report all bind the same12219B/hash. Raw report fields agree with result details. Producer attestation status is VERIFIED in captured Hub evidence; no independent reauthentication of the historical request is claimed.

## Actual Failure

PREFLIGHT_HELD / FIXED_EXECUTABLE_NATIVE_CUSTODY / system_executable_untrusted_write_acl.

Object: C:\WINDOWS\system32\CatRoot\{F750E6C3-38EE-11D1-85E5-00C04FC295EE}; directory, CATALOG_ANCESTOR, CATALOG_FIRST_READ, POLICY_REJECTED. Same held-handle identity is present. OwnerS-1-5-18 is trusted. ACE0: kind0,flags0,length40,mask2032127,matched write bits852310,inherit_only=false,SID S-1-5-80-242729624-280608522-2219052887-3187409060-2225943459. Policy is ORIGINAL_FIXED_SYSTEM_WRITERS; cryptsvc_writer_bound=false.

Fixed R7 custody SHA652b47eb applies its extra account-bound exception **only to exact CatRoot**, via _catalog_root_scope at source line92 and _read_acl at604. The fixedGUID child is deliberately outside that branch, so Native.acl's original writer policy rejects the SID. This is an observed compatibility limit, not evidence that the caller or failure-preserving guard malfunctioned. Do not broadly trust this SID or extend all descendant paths from this result.

_hold_catalog at639 walks parent directories before theGUID child. Reaching the child's ACL rejection implies the preceding CatRoot acquisition/ACL returned successfully in this execution. **This is control-flow inference only.** Evidence keeps last acl_observation and first acl_failure, not all17 observation records; count17 is not17 successful checks. The rejected child did not run the scoped native account binding. The exact root LookupAccountSidW return/name fields are not retained; neither a full-root observation nor a fully successful native catalog path is asserted.

## Unproved and Cleanup

Embedded signature returned0x800B0100; fallback catalog path predicates passed and native member hash was read, but catalog identity/raw hash/file trust/member trust/member_hash_after remain null. _hold_catalog has not returned and its final held recheck is not proven complete. Query pid/start time are null, query_process_started=false, content_validation_complete=false; private channel/login remain false.

Report says handles_closed=true, cleanup_errors=[], admin/context released=true. This is reported cleanup, not a separate OS handle/process audit. Failed result timestamp05:50:02.916210Z precedes captured same-generation heartbeat last_seen05:50:06.803264Z (timestamp05:50:07.571458Z), PID3808, current_task/current_claim_id empty. This supports later scheduler-state release; it does not establish Windows child exit from an empty heartbeat.

Fees0 and economic results0 remain the stated maintenance scope, supported by no_model_call=true, engine_started=false and economic_rerun=false; no billing-ledger audit was performed. Reviewer performed no SSH, native test, provider/network call, source change or task dispatch. Generic report next_action/retry language is not authorization.

## Cloud Handoff

Supply fixed R7 payload9b5e573867a98059056daa336943650c3f998ad0/custody652b47eb, this original capture/hash, preserved raw report/hash, exact child held identity/ACL fields and the previous008 root failure reference. Cloud must separately justify any exact child-scope compatibility change, preserving owner, same-handle identity, bounded native account binding, recheck and refusal for unrelated objects/ACEs. Do not assume catalog-file trust or later stages will pass. Main alone owns any successor qualification and issuance.
