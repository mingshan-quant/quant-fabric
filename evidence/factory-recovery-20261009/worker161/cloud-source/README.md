# Windows held-ACL diagnostic R6

Status: isolated engineering candidate. No deployment, Worker task, PowerShell query,
Windows API, Provider call, financial authorization or formal acceptance occurred.

Received Main commit `37eda60dc717f59d624596c56ec39f68fd7225f6` and the original
Worker160/007 collector/report/release. The report proves the catalog name passed
the earlier tilde rule and then refused `system_executable_untrusted_write_acl`.
It does not identify the failing held object or ACE. This candidate records that
information before the original refusal. It does not infer the missing Windows SID
from fixtures or change TRUSTED, WRITE, ACL rules, signature trust or cleanup.

Only `runtime/worker/qf_system_executable_custody.py` changes at runtime. The four
adjacent runtime dependencies are the unchanged R5 closure. Tests use the real
`Native.acl` parser and synthetic native API buffers; they perform no native Windows
call or query. The existing catalog helper is a preserved synthetic fixture.

New evidence fields are `acl_observation` (latest read), `acl_failure` (first failed
read), `acl_observation_count`, and bounded diagnostic exception types. Each read
has an exact fixed/catalog object path, role and first-read/recheck stage. The
identity on recheck is explicitly the prior held record, not a freshly verified
identity. The same held handle goes to GetSecurityInfo; no extra open is made.
DWORD status, GetAce/SID conversion BOOL and supplementary last error are distinct.
Only owner SID and current/first rejected ACE metadata are emitted; there is no
account-name lookup, ACL body export, full ACE list or pointer address export.
Diagnostic errors preserve the original refusal/cancellation. A parsed inherited
effective write ACE still refuses; INHERIT_ONLY, deny and read-only controls retain
their original behavior. Metadata does not authorize a path or signature.

Run from this complete delivery root:

```text
python -B tests/test_acl_observation.py
```

Final result: 12 test methods pass on Cloud CPython3.12.14/Linux. The initial fixture
failure is retained in FIRST_TEST_TOOL_RESULT.json: a lambda referred to the patched
Native class and the old helper assumed signature_evidence already existed. The
new fixture now captures the real class before that patch and represents an early
failure with no signature evidence. No production implementation was relaxed.

Main owns independent review, exact candidate installation/package pins and any new
lawful onsite observation. Do not replay007. A future Windows report must use this
exact candidate and identify its own runtime/claim/source; existing catalog/member
trust, ACL, held identity and cleanup gates still apply. Actual Windows native ABI,
actual rejected object/SID, catalog/file/member Microsoft trust and query behavior
remain unqualified by this Cloud delivery. Previous005/006/007 failures are intact.

Fee R7 remains HELD under the unchanged CNY1.60 approval. Cost R4 is reported by
Main as STAGED_NOT_ACCEPTED_INACTIVE. Neither is activated or retried here.
SOP2.19 is the current actually read snapshot (SHA in RECEIVED.json); earlier R5
source and original task identity are recorded separately. Actual model routing
was not exposed. Environment publishing is not an engineering task operation.

Native result semantics: [GetAce](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-getace)
uses a BOOL and supplementary last error;
[ACE_HEADER](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-ace_header)
defines INHERIT_ONLY separately from inherited ACE provenance. Those distinctions
are observed without changing the original policy.
