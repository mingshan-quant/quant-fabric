# Cloud ACL R6 Independent Source Review

Verdict: LIMITED_GO_CUSTODY_ACL_DIAGNOSTICS_SOURCE_ONLY. No blocking finding in the affected scope.

Metadata `1e20c4d54fcab10ee9e9560729135fdbb9be8f81`, payload `f308c919b1bdff287ee274eeeb0ec4d7358b33be`, delivery-definition SHA256 `551f3978ed1cd0c1ae5ec51920aaa0751656583f0bcd602bf2de55325df5d411`. All 17 payload files / 207308 bytes match manifest size, SHA256 and Git blob identity. Custody SHA256 is `916d8245541c3f430faa6138c15a449dbb308153da370caeb82effc159c8b1ef`.

## Findings and Scope

- Actual160 policy constants, validate_acl, catalog naming, FILE/member trust, held identity, acquire/release and close policy remain unchanged. The three custody ACL call sites normalize exactly to the prior calls; observations add context, not acceptance.
- Nine independent test methods passed. They include 84 paired full-custody fault/control cases against actual160 and 28 paired native-parser vectors. These use fake native callbacks, not Windows DLL execution.
- Diagnostic dict-update/attachment failures preserve primary rejection objects and cleanup. Cancellation preserves the original SystemExit and closes held handles without reaching downstream member trust. Native.acl retains `(owner_sid, rows)` return shape, DWORD security status and BOOL GetAce/SID conversion semantics; allocated descriptor/SID free counts match baseline.
- Metadata keeps fixed object context, bounded SID strings (256), existing ACL limit128, one rejected ACE and diagnostic errors capped8. It adds no account lookup, file body export, pointer export or new native ACL reads. The 129-ACE input rejects before GetAce. The 128-ACE case identifies rejected ACE127 without exporting all rows.
- Publisher, FILE/member trust, catalog/member hash drift and wrong catalog path still reject. Twelve author tests independently replayed under offline audit also pass; they are not counted as independent cases. Python3.13 AST rendering uses show_empty=True solely to reproduce author's3.12 pin format; source/pins unchanged.

## Actual007 Boundary

The immutable capture `16e8b78ef5c9fe326718202525e81cfacb2045a9f46ae6bdeeb7ab66544315c0` remains failed, PREFLIGHT_HELD / FIXED_EXECUTABLE_NATIVE_CUSTODY / system_executable_untrusted_write_acl. Its accepted tilde catalog path is reused in paired tests. It does not identify the rejected object/SID/mask: new ancestor, catalog file or already-held handle recheck remained possible. R6 can supply diagnostics but these tests cannot reconstruct missing native facts or qualify Windows trust. No replay of007 occurred.

## Transfer Boundary

Only exact custody bytes plus necessary client version/maintenance contract identities qualify for downstream packaging. Cloud bundled private helper `5ce13cccc5a98d88f3cd4f8ee753894d0d44bfc3d8699649957b442f957083b8` is historical and NOT approved as replacement. Actual160 helper `5cb8c70a5f651a69f56027ffaec30a015fecc7744426339ccae191a9d0d867a9` is the proper adaptation baseline.

No Windows/native task, socket, provider, paid call, production write, SSH, repository edit or Hermes/Registry signature. Reviewer is not Cloud R6 author; prior159 packaging authorship is disclosed. Actual native acceptance,161 activation and008 claim/query/cleanup remain unproved by this source review.
