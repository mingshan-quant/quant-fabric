# Actual010 Limited Native Review

Verdict: **LIMITED_GO_ACTUAL010_NATIVE_CUSTODY_AND_READONLY_PREFLIGHT_OBSERVED**.
No blocking contradiction found in the fixed capture and its two raw reports for this scope. This is not remote-channel, installation/change, Hermes/Registry, financial or economic qualification, and grants no new invocation.

## Fixed Evidence

- Capture `NATIVE010-6724-6736.json`: 193418 bytes; SHA256 `82fc512a2ad6291bea4c9a3c3278a16cc594213519252969641eeefab12d88c3`.
- Main report: 32429 bytes; SHA256 `2145e8f75722e6fdde78f9269a5c140c6798a1d7068b7a331e8a664e03bebbdb`.
- Terminal release report: 1554 bytes; SHA256 `7539755a2282341dc554300421e63de7241c5b28c55962a261740c310ebaa548`.
- Worker163 generation `bea6c70bf0624d63baadb3d0e799a812`, observed worker PID9972, native token SID `S-1-5-18`; package `23c5b321d6deed904378d80adafb44eee7fbea498fdf0bb32c674436fd163d81`, source `e411093f824c03cb6947c05cbf26f0c8f85e1451907ac22f13eb78b9d97efba6`.
- Existing package/intake qualifications, original four pins, actual caller files, input, manifest identity and eight dryrun/ingest intent/result/wire artifacts match. Nine captured projection byte hashes and both report index/content bindings match. Prior source/package review reused, not rerun.

## Single Execution and Release

Canonical ingest6724 at14:33:25.153797BJT; claim6729 `a3bbc2b961164bba84286512031084fa` at14:33:57.264806. Running6733 is a lease renewal of the same claim, not another claim. Evidence6730; one success result6734 and completed projection6734 with matching lease fence; release evidence6735 and completed/released projection6736 share release ID `b27e0eba0758` and the original result identity.

This is a bounded claim about supplied6724..6736 exact010 rows, not all historical task IDs. Dryrun's `ingested` entry is a preview: `dry_run=true`, canonical transaction null, no post-write confirmations and evidence_path null. The verifier initially assumed an empty preview list, then was corrected to this actual wire schema; this was a review-harness assumption, not a candidate defect or production rerun.

The worker observation is **not a fresh idle heartbeat**: last_seen14:34:09.217097 precedes result/release, and its current task/claim remain populated. Canonical terminal release is established, but does not prove worker PID9972 exited or later became idle. No such inference is made.

## Native Custody and Query

The fixed PowerShell executable was held by native handle, SHA256 `8bb6fa8c283b4d92120b1ef249a9b311b0f804d4cabbe9981159976c8be76a5e`. Embedded verification returned `TRUST_E_NOSIGNATURE`; successful validation was the explicitly recorded cached Microsoft catalog-member fallback, not an embedded-signature success.

One native enumeration selected `C:\WINDOWS\system32\CatRoot\{F750E6C3-38EE-11D1-85E5-00C04FC295EE}\Microsoft-Windows-Client-Features-Package~31bf3856ad364e35~amd64~~10.0.26100.9457.cat`. Both catalog-file and member trust verify/close returned zero with allowed publisher and zero signer error. Member hashes before/after match `aa8081b5700150d9bd06ac161f164b257f022b122f055b2707c64ec44b7517a1`; raw catalog SHA256 `4cd19d90dbf90e147ebc04127a240412237d9aa2ee2f6c7ea5272f7532772161`.

Final retained ACL record is this same catalog file/identity at HELD_RECHECK, ACCEPTED with original trusted owner, no rejected ACE. Its `cryptsvc_writer_bound=false`: this file did not need the extra CryptSvc writer allowance. Root/GUID acceptance and any necessary native account-name binding are supported by fixed R8 control flow, **not three retained raw ACL records**. `acl_observation_count=130` is not130 distinct objects or a complete ACL trace. Owner trust was not broadened.

Fixed custody source SHA256 `9118bdb7a24e7554455433cf16d506bd4dab4dc76fe00787bc9596c2f07f5d01` enforces identity/ACL equality in `_check_held` (line659), single member-bound catalog selection (line666), content and ACL rechecks (line750), and final check/close (line758). Final report says handles_closed=true, no cleanup/ACL diagnostic errors, catalog context and admin released. Revocation is LOCAL_CACHE_ONLY_NOT_ONLINE_FRESHNESS. This verifies reported execution against fixed code, not fresh OS inspection.

Query PID13244 ran14:33:58.093802..14:34:05.183032, returncode0. Its Windows Job evidence reports containment, root/tree exit confirmed, ActiveProcesses=0, successful termination/close, no errors or timeout within the2-second cleanup bound. This is actual owned-query exit evidence separate from terminal release. Pre-query validation count82/handles_closed=null is an earlier snapshot; final count130/handles_closed=true is the final custody state.

## Windows Observations and Boundaries

- Internal `status_ok=true`, phase `PREFLIGHT_OBSERVED_NOT_CHANNEL_OR_CHANGE_QUALIFICATION`; **scope_complete=false**. Listener query is QUERY_UNAVAILABLE; empty rows do not establish port22 absence.
- OpenSSH.Server capability NotPresent; sshd and Tailscale services MISSING; fixed Tailscale executable MISSING. No remote login or private-channel success was observed.
- Local user v1784 is observed enabled/direct administrator member. WTS session1 Active matches the native local-computer domain/account; **local_login_verified=true**. This local interactive session is not SSH/Tailscale login qualification. Profile directory existence alone is not login proof.
- No private-key/token content read, Tailscale login, installation, service/firewall/driver change, engine start or economic rerun reported. `private_channel_qualified`, `windows_tailscale_login_qualified`, and `result_accepted` remain false. Job containment is not a network sandbox claim.
- Review performed no network, SSH, dispatch, candidate import, native rerun or production write. Economic results0; original maintenance scope remains zero-fee/no-model. No billing audit or expansion of the1.60 HELD financial branch is claimed.

Only this new directory contains review outputs. Original008/009 failures, source/package freezes and Main collector remain untouched. `verify_native010.py` is an offline reproducible evidence check; it never invokes the candidate and refuses conflicting existing outputs.
