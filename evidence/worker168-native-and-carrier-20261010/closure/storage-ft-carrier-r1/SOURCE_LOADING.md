# Exact source/loading boundary

| Original source | Binding / use |
| --- | --- |
| `../storage-dio-artifact-name-r1/runtime/qf_research_d_io.py:110,261` | Original claim/owner guard and durable reserve/start, reused without edits. The carrier calls `_guard`/`checkpoint` on the already-installed DIO, not a task-provided capability. |
| Original Worker167 source, `_prepare_research_input_artifact:1804`, `_research_artifact_prepared_result:1764` | Actual materializer returns root, manifest, manifest SHA and verified component context. Carrier reads exactly that root's original manifest; no network or alternate artifact source. |
| Original Worker167 `_prepare_deterministic_validator_metadata:5710`, support/env construction:5915 | Existing launcher/support paths and six metadata environment fields. Original metadata helper is included byte-for-byte. Metadata bundle/audit paths must stay in the owned task backtest tree. |
| Original Worker167 `_run_structured_backtest:9417`, `_run_process:3754` | Two callsite insertions inside one method. Existing process/lifecycle remains owner; DIO still sets task cwd and TEMP/cache. Unrelated cost-producer and non-DIO command implementations are not replaced. |
| `../storage-ft-fixed-output-r1/candidate/fixed_export.py` | Byte-identical copy named `runtime/qf_ft_fixed_export.py`; original 15-test export scope reused, not rerun. Its original FT module pins and one selected strategy/input checks remain mandatory. |
| `runtime/qf_ft_fixed_carrier.py:167,264,307` | Parent prepare, child load/consume, logging/constructor/start/export hooks. Sibling code hashes travel in the checkpoint-bound carrier and are checked before use. Actual release trust remains the original Worker update/consumer chain. |
| `runtime/qf_freqtrade_offline_launcher.py:7` | Controlled carrier load first, pinned engine-source check, original metadata installation, hook installation, original runpy entry. Normal non-carrier metadata launcher behavior is retained; it creates no D permission. |

`BUILD_REFERENCES.json` fixes original Worker and byte-identical dependencies. `RESULT.json` fixes the full runtime/test/patch identities and inherited manifests. Full Worker output is generated only in memory for patch/AST verification; no replacement Worker tree is emitted.

Re-run tests only in an isolated copy with no existing `TEST_RESULT.json`/`TEST_OUTPUT.txt`, using `python3 -I -B run_tests.py`. The receipt runner is create-only and will not overwrite old results. The direct `test_carrier.py` command can run without writing those receipt names; fixture writes stay in its own temporary directory under this candidate and are cleaned up. No test calls the original FT/metadata runtime, network, live database or production checkpoint.
