# Exact six-method identity across Python 3.11 / 3.12

Same original Cloud Source24 task and branch. R1 payload31ddd6e80df69b3ea776634a5f711b0692e51179 and metadata199e7f453fbf68d2941c3b70392136f1f2f2fc4e remain frozen. Only this version's consume_full_material.py implementation changes. Thirteen other runtime files, including eleven original sources/helpers, execution-contract.json and input-job.json, retain exact R1 bytes. The strategy, formulas, costs, parameters, data references, eligibility rules and admission are unchanged.

## Proven cause and narrow change

The original Mac finding5b97947e7a70c7256c65059262c698e87ed45785: evidence/onsite-integration-20261007/full-material-r1/ONSITE_FINDING.md was actually read through native GitHub. On identical rendered source8a4e72696b9ef3857bb7fda1ca3f7e567117a1006b80e99a51d40ccdce9f60de, Python3.11.15 returns raw six-method AST0119442470ef1042471c99e3db6d7e4d80eff26a488044cc4dc87976f4dde1a5. Adding only empty FunctionDef.type_params to its diagnostic copies produces the original Cloud3.12 hash294b00fb1772d5cf869fff5b3fb3553f543f6af21b098d9b389e6f9b49a7ad93 exactly. Python's primary AST documentation records the field's addition in3.12: https://docs.python.org/3.12/library/ast.html#ast.FunctionDef . This proves a serialization difference, not changed strategy bytes.

Before constructing the executable methods, R2 requires the same complete rendered UTF8 SHA, the exact class, six method names/order/cardinality, and fixed semantic AST0119442470ef1042471c99e3db6d7e4d80eff26a488044cc4dc87976f4dde1a5 under quant-fabric/rendered-method-identity/2. It omits only absent/empty FunctionDef.type_params on deep diagnostic copies. Nonempty or malformed type parameters are rejected, and every other AST field remains in the comparison. No hash whitelist, AST text replacement, syntax rewriting or executable-node modification is used. Unknown future AST changes fail closed rather than being broadly normalized.

The original consume_candidate.py generated_methods/evaluate loading interface remains byte-identical. Its interpreter-specific raw proof must equal the raw proof computed from the already verified methods. Raw AST SHA and Python identity are still emitted as diagnostics, alongside the schema2 semantic SHA and unchanged complete source SHA. The original output/input schema1 and input job remain compatible; schema2 labels the new method-identity rule explicitly. Full archive/member/old48-context/source-postcheck guards and the original dataframe behavior are unchanged.

## Review and original data-node handoff

delivery-manifest.json contains the complete fourteen-file runtime closure. Stage it into a new isolated engineering directory, preserving originals/ and reuse/ relative paths; fixtures/rendered-strategy.py is only for narrow review and is not required by the runtime consumer. Use the original Mac's already qualified data-node Python3.11.15 with pandas3.0.5/numpy2.4.6; do not replace it with the Hub API venv, which has no pandas. The exact interpreter entry path is held by that original integrator and is not guessed here.

```bash
"$QUALIFIED_DATA_PYTHON" -B consume_full_material.py --root /opt/quant-fabric --input input-job.json
```

Use the same original zero-network, project-readonly, credentials/ledger/home-inaccessible one-shot isolation and original readonly input mappings if still applicable. Capture bounded stdout/stderr and final original hashes. Consumer remains15s phase-bound, with the existing parent30s/512MiB envelope. This is the material engineering route, never the refused SDK R7 route or a substitute actor. No new install, daemon, Worker, SDK, Provider, permissions change or dispatch is required by this delta.

Nine new narrow tests passed on actual Cloud Python3.12.14; no old suite or archive was rerun. They include actual pinned helper construction (no dataframe), explicitly simulated3.11/3.12 diagnostic schemas, true formula/new-field/nonempty-parameter/source drift and six-member failures. tests-method-identity.txt and consumer-delta.diff are the bounded originals. The source fixture is exact existing rendered code, not market data; it cannot supply the missing Cloud archive. Actual3.11 R2/full-history execution remains the original data-node qualification to perform after applicable independent delta review.

## Preserved failure and qualification limits

Mac R1 first isolation passed8/8 but task0600 was unreadable. The second passed8/8 using four exactSHA readonly temporary mappings114507B, now reclaimed; original permissions and all post-run hashes were unchanged. It read/checksummed9984 futures /9984 mark /1248 funding, reconstructed the original48 context and passed scope/feasibility, then exit2 at UNCHANGED_CANDIDATE_COMPILATION / ORIGINAL_SIX_METHODS_CHANGED in2.010s. These failures remain in original Mac evidence; R2 does not relabel them or claim full dataframe execution occurred.

R2 has not yet run the complete dataframe at the real node. No signal counts, trades, PnL, OOS or semantic parent acceptance are inferred. Formal parent trial/prior-key binding, actual Freqtrade informative merge, applicable Source24/runtime/independent acceptance and original resource/Root/Registry/admission remain separate (see unchanged FORMAL_PARENT_GAP.json). Successful consumer exit0 will still mean FULL_FIXED_MATERIAL_ENGINEERING_CONSUMED_NOT_ADMITTED with status NOT_QUALIFIED. Finance remainsHELD, historical feesUNKNOWN; no new research budget, signature, marker, grant, queue/ledger mutation, request001 regeneration or request002 release. The two SDK R7 pre-start refusals remain stopped.
