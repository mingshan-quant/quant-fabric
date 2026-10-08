# Existing consumer interface and maintenance004 receipt

The same Cloud task received Main's maintenance004 success report. It reports
both versions' six actual synthetic engine groups, 36 equal comparisons, a
Windows Job active-process-zero observation and two stored ACKs. The archive is
5,861,812 bytes / SHA256 3a48bcbebd517c421d2bb607ac75642b6e247b53886625554e0646f15db410a9;
the JSON is 7,033 bytes / SHA256 35bc7854cb3d57636da002d9a9b0925c9fbbe936dfafaf52d34e7a2e0e631ba7.
This turn receives that report; it does not repeat or independently attest the
onsite execution. Main's exact Git receipt is pending. See RECEIVED_004.json.

The needed finite cost implementation already exists in cashflow payload
0f3473fd8298f89b07673d53e430206b3dc18280 / metadata
9aa7710594bebbd9775509b04bcb7f37074573be. Its manifest SHA256 is
65071139d3b2c8f5a4efda93a5a52d8749f16f3660fdca6eb84acc637829f86e.
The Main-owned receiver-compatible descriptor is at commit
2c885a7ed6f7306d0e83f0dd10404f51a777f6dc,
evidence/freqtrade-onsite-intake-20261008/cashflow-v2-r1.json.
This note references those original files; it exports no duplicate source.

The two pure APIs are:

```
build_cashflow_evidence_v2(export, strategy, params,
    *, runtime_version, runtime_identity)
check_execution_v3(export, metadata, params, strategy, embedded_strategy,
    runtime_version, *, execution_contract, runtime_identity,
    summary=None, expected_run_seconds=None)
```

ADOPTION_INTERFACE.json supplies exact fixed contract fields, required source
pins and the four Main-owned seams. Use an explicitly versioned 2026.9/schema2
request; use native-v3 for cost-bearing recomputation. Preserve the old strict
2026.8 entry and the facts-only v2 entry. Bind actual installation/runtime source
identity to the same task's original native stats, CLI metadata, strategy bytes,
summary and execution window. The summary's cashflow must equal recomputation.
Keep v1 audit readers strict; a new envelope must carry new identity fields.
Do not obtain runtime identity by treating requested constants as observations.

Read-only evidence was the published Main branch commit
9ce9f3ad7afc181123124c464ae6a1bacaa8344a, not a claim about installed148:

| File / Git blob | Observed seam |
| --- | --- |
| runtime/worker/local_worker_client.py / 9da975f9abd0d4eb1f0f586dcaab0b5ace3b6d24 | lines 8892-8895 call legacy cashflow; 9249 onward call artifact recomputation; 9583 onward consume native facts |
| runtime/worker/qf_native_execution_artifact.py / facf42a3df17926904cd6b0f9cc93858f0e94985 | AUDIT_KEYS excludes new source profile fields; make/read capsule use v1 scope; line 227 calls strict check_execution |

No Cloud arithmetic defect is established by this successful comparison. This
turn changes metadata only. Main owns consumer glue, packaging, deployment and
onsite qualification. Existing fixed consumers can be reviewed and bound to
already captured engineering originals without another engine or paid run.
The 004 raw core exports alone are not the full native CLI source capsule.

Signed trade funding is added once; missing funding is not zero. Keep fee,
slippage and registered stress values from the applicable frozen request. This
finite minified-order profile rejects unsupported full-order histories and
partial-fill/adjustment/liquidation semantics. It is not a general live ledger.
All eight native fact groups must MATCH, with VALID/valid/complete cashflow and
genuine original custody; arithmetic validity cannot grant economic admission.

Main's fixed receipt and current consumer source identity, complete applicable
native envelope, independent qualification and the real Hermes/Root/Registry
resource decision remain separate. No future reviewer's own receipt is needed
to construct or inspect this interface. This definition supplies no rates,
resource, acceptance or permission to rerun economic requests. Financial HELD,
historical costs UNKNOWN and all earlier failures remain intact.
