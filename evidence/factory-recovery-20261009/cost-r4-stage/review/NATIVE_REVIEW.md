# R4 Inactive Custody Native Review

## Limited conclusion
LIMITED_NATIVE_R4_CUSTODY_VERIFIED_NOT_ACCEPTED.
The fixed create-only custody was actually executed and its artifacts independently read back once from Hub. This is not Hermes/Registry acceptance, activation, new governance/research resources or an economic result.

## Actual execution and readback
- Execution: 2026-10-09 12:02:05.437468 through 12:02:06.365322 Asia/Shanghai (original UTC retained in evidence).
- PID268807; InvocationID e534aae1312745239f8a6504e11fd50c.
- native/client return0, reaped0; fixed stage c369c5e7489b7512a4d30ca84460ba04a17926cefebfed409eef9f051495407c, corrected wrapper 8dc2b6211dece87ec8f3c7319e268ab3fc700f5eace6531f4c061529b3fb481d.
- Fresh readonly Hub capture: 2026-10-09 12:03:51.212889 Asia/Shanghai. Exactly one SSH session, no retries, no candidate imports, no fixture rerun.
- 43+5+3=51 files /1114742B: complete directory inventory, hashes, byte counts, inode/state, ownership/mode and journal INTENT/PREPARED/COMMITTED compared. No HELD/retirement uncertainty records for the three production custody groups.
- Captured Root pointer, research pointer and canonical controller match PREIMAGE and end-of-stage preservation. Canonical controller remains 962cb5231e36e5e5d8033b6e69458e401ea3796b63e83946cd3e3992d0dfcedd /49239B.
- All ten local evidence copies are now present and byte-identical to Hub. This verifies current copies, not an unobserved earlier SCP process exit.

## Isolation and cleanup
The actual systemd profile binds the same PID/InvocationID/cgroup and shows ProtectSystem=strict, Root read-only, exactly reports parent plus batch output writable, PrivateNetwork=yes, NoNewPrivileges=yes, no capabilities in CapabilityBoundingSet, KillMode=control-group and45s RuntimeMaxUSec.
The fixed stage requires successful /proc CapEff==0, NoNewPrivs==1, network namespace different from PREIMAGE, inaccessible SSH directory, unwritable ledgers/config and current cgroup binding before executing the custody operation. It exited0. This supports these checks for that process, not an entire-host/hostile-root sandbox claim. The new netns inode and raw /proc status were not separately persisted, so no invented numeric inode is reported.
Actual interpreter: /opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11; current API-venv resolution matches. MemoryMax256M is requested in argv, but effective MemoryMax is absent from the captured profile and not independently verified.

stop returned5 with 'Unit ... not loaded'. Preserve that result: the --collect transient unit had already disappeared. Historical and fresh observations both show inactive/not-found, MainPID0 and the exact owned kernel cgroup absent. Thus this rc5 is not evidence of a surviving task or failed cleanup. No exit status was rewritten.

Native FIXTURE.json and associated receipt statements were read, not rerun. They report each group's real stage/retire and duplicate-target rejection inside the isolated fixture. Production custody targets are not retired.

## Boundaries and successor
State remains STAGED_NOT_ACCEPTED_INACTIVE. No candidate execution, activation, signatures, allocation, models or economic dispatch by this review. Main retains real governance acceptance, applicable resource and later activation/first lawful consumer-result qualification. No Dots/Hermes receipt is inferred from this local review.

Machine evidence: NATIVE_RESULTS.json. Complete original capture: NATIVE_HUB_READBACK.json, SHA256 2cb8b2d0e6eb77651967a8ca58adc80e0b48fe81618e43421b72b23d1724c6b1.
SSH stderr only contains the existing non-post-quantum KEX warning; no configuration was changed.

