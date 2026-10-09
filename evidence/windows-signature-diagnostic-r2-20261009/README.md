# Fixed PowerShell offline signature diagnostic successor

Candidate only, engineering custody. No deployment, query launch, actual native
Windows verification, Provider request, research or financial acceptance.

This is the same Cloud task 01a0fea2-92db-7268-a6ac-326d6661102f, branch
codex/source24-loader-offline-20261003. Original payload 088890245294b39d8276784c193e30161a8a428e
and metadata ed3f492b620e85e7f8b39b486b3b576eb53d27a5 remain unchanged.
Only two implementation replacements: qf_system_executable_custody.py and
qf_windows_private_maintenance.py. Three supporting modules are unchanged r1
bytes and are included for the complete isolated test/import closure.

Main reports private003 failed before query launch at
FIXED_EXECUTABLE_NATIVE_CUSTODY / system_executable_offline_signature_rejected;
claim 55e50b3982cf43bd928b96284692956f, sequence6515, evidence 2927B,
SHA256 5e7d1056473f6400d440ae3a2d817e1875215409d964e65cc9d164d991275e02.
The raw record was not directly fetched here. Its actual trust status and cause
remain UNKNOWN. The counterexamples in tests are explicitly synthetic API doubles.

## Contract retained

Only the exact inbox PowerShell path, native x64, no reparse, trusted ACL writers,
bounded hardlinks, held read-sharing-only executable handle, full SHA check after
valid signature and identity/ACL checks remain. No general path exception.
WinVerifyTrust returns LONG (not HRESULT): only zero is accepted. Policy remains
UI_NONE=2, REVOKE_WHOLECHAIN=1, CHOICE_FILE=1, flags=0x3080, action
WINTRUST_ACTION_GENERIC_VERIFY_V2; no online revocation or catalog fallback.
Provider signer error/count/chain and Microsoft publisher checks remain.
https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-winverifytrust
https://learn.microsoft.com/en-us/windows/win32/api/wintrust/ns-wintrust-wintrust_data
https://learn.microsoft.com/en-us/windows/win32/api/wintrust/ns-wintrust-wintrust_file_info

## New observations

Failure during guard entry attaches bounded system_executable_diagnostics to the
same raised exception; the existing query wrapper retains it as
system_executable_custody, while first_cause and query_process_started=false remain.
No rejected exe body is read merely to obtain diagnostics. Held file identity and
ACL SHA bind the pre-verification observation, not a successful post-check claim.
Signature diagnostic records actual signed LONG/unsigned hexadecimal status,
optional symbolic hint (not inferred physical cause), supplementary last-error,
VERIFY and CLOSE independently, state presence, ABI sizes/offsets, exact policy,
signer error and publisher allowed boolean. No raw certificates, unknown publisher
name, exception message/stack, credentials or environment dump is exported.
Missing native result remains null, never zero. CLOSE is attempted after VERIFY;
secondary close failure is retained without replacing the original exception.
Close failure alone still rejects. Native state addresses/handle values are not
exported; volume/file identity is sufficient for the observation binding.

## Complete isolated invocation

From this directory (runtime/worker and tests are both supplied):

    python -B -m unittest discover -s tests -p 'test_*.py' -v

22 tests passed on Linux Python3.12.14. No PowerShell process or Windows DLL was
executed. Native x64 ABI layout checks are doubles on this host; actual Windows
wchar/DLL loading, return codes, cache/chain/publisher remain onsite dependencies.
No unrelated handoff test referencing external inputs is included.

Main's next authorized qualification may inspect system_executable_custody:
signature_diagnostic.verify/close, ABI/policy, held_file_identity, acl_sha256,
handles_closed and query_run.first_cause. Do not replay private003 automatically;
any fresh qualification/dispatch must use the original onsite responsibility chain.
No hypothesis of missing roots, catalog-only signature, offline revocation failure
or Python ABI defect is promoted to a Windows conclusion without those originals.

Current rules read previously: SOP2.19, 52295B,
SHA256 dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9.
Historical r1 rules remain historical. Actual model routing NOT_EXPOSED.
Fee send-once-r2 remains HELD; CNY1.60 unconsumed per Main; no HF403 retry.
