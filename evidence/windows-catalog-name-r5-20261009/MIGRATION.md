# Catalog filename compatibility R5

Engineering candidate only. No query, Windows DLL, Provider, deployment, resource
registration or signature performed by Cloud. Main is the onsite integrator.

The exact native006 capture at Main commit
`ca216bea4496c592f612d3e500f90cdbb1038841` was read through the existing GitHub
channel: 73826 bytes, SHA256
`8b59222f558b0ece08e8e15bd6613d7eba040ae062e2cd4e2698ead3de4f472f`.
Its native catalog path has 152 characters; all original directory, spelling and
traversal predicates passed. Only the filename alphabet refused `~`. Catalog
file/member verification was not reached and the query did not start. The old
005 path remains UNKNOWN. All historical failures and published packages remain.

This successor adds only `~` to the existing bounded filename continuation
alphabet. It preserves the exact native-returned path without normalization,
short-name expansion, caller-selected paths, new roots or extra depth. The first
character rule, 124-character basename bound, `.cat` suffix, total path bound,
NUL/ADS/traversal rejection and exact installed CatRoot subsystem are retained.
Both gate and diagnostic use the same alphabet. Diagnostic schema is v2 with
`filename_matches_cat_rule`; Native's diagnostic-only exception fallback also
reports v2. Other Native behavior and all four companion runtime files are exact
R4 bytes. The new manifest must bind the changed custody file; never reuse R4's
manifest identity with R5 bytes.

Microsoft documents that the native CatalogInfo function returns its catalog
filename and that Windows filenames may contain tilde. This does not prove the
returned catalog trusted, nor does a tilde imply an 8.3 alias. No alias is expanded:

- https://learn.microsoft.com/en-us/windows/win32/api/mscat/nf-mscat-cryptcatcataloginfofromcontext
- https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file
- https://learn.microsoft.com/en-us/windows-hardware/drivers/install/catalog-files

The original held handles, identity/ACL and byte rechecks, SHA256 native member
hash, cached offline policy, Microsoft publisher requirement, catalog file trust,
member trust and cleanup remain required. Successful naming is not authorization
or evidence of those later native checks. Do not disable cache-only policy or
replace trust status with a filename check.

Complete isolated test dependencies are included. Run from this delivery root:

    python -B tests/test_catalog_names.py

Eight tests pass on Cloud Python 3.12.14. Native calls are explicit synthetic
doubles, not Windows qualification or paid/model execution. The exact old rule
is retained in a fixture and refuses the observed path. Tests also exercise the
real custody/trust chain with doubles and the observed filename, then refuse
wrong trust/publisher/ACL/member/byte identities, malformed paths, and preserve
first cancellation during cleanup. First-run fixture failures are retained in
evidence/QUALIFICATION.json with the original native Shell chunk identifier.

Main should use the existing fixed private-maintenance entry and actual verified
package manifest with these five runtime closure files. No new task-selectable
argument, executable, command or path is introduced. Worker package/version,
registration, onsite bounded invocation and acceptance remain Main's write area.
Any future authorized native observation must report catalog and member results,
held identity/ACL/rechecks and cleanup accurately; no automatic replay of 006.

Production SDK remains reported 0.21.5/f97608f after Main's recovery. R6's limited
construction qualification does not authorize business session/provider use.
CNY1.60 remains HELD; CNY2.17 is not approved; Cloud Provider calls remain zero.
