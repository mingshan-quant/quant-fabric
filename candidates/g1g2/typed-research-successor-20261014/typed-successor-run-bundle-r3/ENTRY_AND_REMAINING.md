# Private RUN bundle namespace forward R3

R2 remains frozen NO_GO for a Python namespace collision between `shared.py` and `shared/__init__.py`. R3 merges every core and private bundle pin, then rejects duplicate canonical Python module names in both the pure builder and the actual profile contract. Core-to-bundle, within-core, within-bundle and cross-bundle aliases are covered. A package and its distinct child remain valid. The original v1 contract AST, role32 and byte/count limits remain unchanged.

`python -B verification/namespace_forward.py` executes 11 focused plain-data checks. It calls no staging, install, application, issuer, engine or Provider. R2's 13 tests and one staging result are retained with their historical scope; they were not rerun or relabeled.

The unchanged staging entry is `python -B runtime/stage_run_bundle.py --root ROOT --base-profile-path RELATIVE_PROFILE --base-profile-sha256 EXACT_SHA --staging-directory NEW_EMPTY_PHYSICAL_DIR`. Its builder now rejects canonical aliases before any staging write; loader verification rejects them before install. Only Main owns actual source staging/adoption/publication. This candidate has no loaded, native, resource, new role, grant or economic acceptance. Existing expired scopes and retained charges/UNKNOWN remain intact. The finite rule's prior static-only qualification is not upgraded by this namespace fix.
