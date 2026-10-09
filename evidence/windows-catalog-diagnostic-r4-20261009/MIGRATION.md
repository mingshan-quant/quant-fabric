# R4 catalog path observation — diagnostic candidate only

Exact Main original a5f46d6b4ae1e67fb4be4a8b4a827f4281865951, worker158/NATIVE005-6573-6592.json, 68677 bytes / de8549e0c876d2cfcf8068a1227e82701ab12d153e50e50be739d266aa40cee9 was read and preserved locally. Actual005 completed acquire/hash/enumeration/info, then rejected catalog_path before storing its value. That original does not contain the returned path; its exact rejected predicate and root cause remain UNKNOWN. This successor does not replay005 or infer the real cause from a synthetic tilde path.

Only qf_system_executable_custody changes: after successful CryptCATCatalogInfoFromContext, capture its returned path, character/UTF16 length, representation hash, original predicate results and first failed predicate BEFORE the unchanged catalog_path guard. Observation is diagnostic only, does not normalize/authorize any path and does not open catalog/secret/environment bodies. Native CatalogInfo is bounded to260 wchar. Defensive standalone diagnostics cap raw text at1024 characters and predicate parsing/hash at4096. No arbitrary task input is admitted. The exact original path rule AST is included as a fixture and compared.

Signature, cached-only WinVerifyTrust, Microsoft publisher, held executable/member hash, catalog path custody/ACL/digest, context close and identity rechecks are unchanged. All four other runtime closure files remain exact R3 bytes. Rejected paths still cannot open or trust a catalog; successful synthetic paths still traverse the original trust chain. Prior errors keep the same rejection reason and cleanup. No network, signature bypass, arbitrary executable or maintenance command is added.

Run only:
    python -B -m unittest discover -s tests -p test_path_observation.py -v
from this delivery directory. Seven targeted native-double tests passed. Initial four test-field key errors are preserved; the assertions were corrected to real held-custody cleanup fields without modifying runtime behavior. No Windows DLL, actual EXE, process, Provider or old suite was executed. Cloud ctypes ABI is not Windows qualification.

Main owns the qualified package, applicable independent review, real Windows native observation and any later deployment. The new diagnostic can establish the next actually returned path and predicate; until then actual catalog cause is UNKNOWN and private execution remains HELD. Original003/004/005, Root/resources/fees and held files are not modified.
