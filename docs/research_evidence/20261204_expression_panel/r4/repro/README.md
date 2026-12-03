# Closed-panel interface replay

This is a synthetic engineering experiment. It does not establish SDK installation,
economic qualification, signing, production adoption, fills, fees or profit.

The final replay uses seed `20261203`, 30 pairs, 337 hourly rows, six frozen
expressions and eleven decision points per expression. The exact canonical JSON
input is stored as `canonical_input.json.gz.b64`; decompression must reproduce
SHA-256 `eca88d3856d7390e5d53ad461b0c19e0c65ecd90aabca1c06c907407ce6ce250`.
`INPUT_MANIFEST.json` records the byte counts and successful reconstructed hash.
Fixture loading does not depend on a test module or a machine-specific path.

## Run from ordinary checkouts

Python with NumPy and pandas is required. Use the original frozen checkouts:

- `--source-root`: Main candidate `d4701e2e439a9a8b24881d6cf568c3e8f637477b`.
- `--baseline-root`: expression prototype `6ab934df39028bfb2ade63330502bc2eac70c5d4`.
- `--candidate-root`: the reviewed candidate containing the two updated expression files.
- `--oracle-root`: frozen main `9dccc67eb6a1c9c239f5603a0ecebe6059c5237e`, supplying the unchanged alpha, selection and archive modules.

```bash
python compare_closed_panel.py \
  --source-root /path/to/main-candidate \
  --baseline-root /path/to/baseline \
  --candidate-root /path/to/reviewed-candidate \
  --oracle-root /path/to/frozen-main \
  --output-dir /path/to/new-results
```

The default `--arm ALL` starts a separate Python process for A, B and C. Use
`--arm A`, `--arm B` or `--arm C` to repeat one arm. Existing output files are
refused. `--input` can locate the same compressed fixture elsewhere.

A loads the baseline adapter and core. B loads the candidate and invokes its
actual conditional `bind_closed_panel` through the original Main attachment AST;
the original `RuleDataProvider` merges the fields. C loads the candidate and
performs the alternative adapter-side merge using the same original extra rows.
All arms load the operators from `--oracle-root`, even when the implementation
checkouts contain their own copies. The Main source Git blob is checked before
extracting its original functions. Per-run results record all relevant source
SHA-256 values and the replay script's SHA-256.

The comparison invokes the actual adapter for the first pair and checks its
decision fields. It compares the full frozen pool against the complete-input
core oracle at all eleven points: score values, score dictionaries, long/short
sets, and complete point records are checked exactly, without `allclose` or a
ranking tolerance. This is an interface comparison; the base `IStrategy` is a
minimal constructor stub, not an installed SDK run. The independent adapter
test covers additional original Main and SDK dispatcher AST branches separately.

## Results and scope

| Arm | Complete points matching | Score values matching | Book sets matching | Missing expressions |
|---|---:|---:|---:|---:|
| A | 11/66 | 330/330 evaluated | 11/11 evaluated | 5 |
| B | 66/66 | 1,980/1,980 | 66/66 | 0 |
| C | 66/66 | 1,980/1,980 | 66/66 | 0 |

The final raw results are `arm_A_v2.json`, `arm_B_v2.json`, `arm_C_v2.json`.
Final single-run B wall/CPU time is 1.773632/1.770974 seconds, peak RSS 69,036 KiB;
C is 1.990201/1.987157 seconds, peak RSS 69,296 KiB. These timings cover the
expression/adapter comparison loop, excluding process startup and fixture setup;
peak RSS includes the process. A has fewer valid expressions, so its shorter
runtime is not comparable successful throughput. One run does not establish a
stable performance advantage.

The original first-version decimal-conversion failure remains represented by
`failures/expression_panel_v1.py` (SHA-256
`9597b61578076d5c701ffdd49b8e23194a21519c67c907e57e2fefbd0a3febec`).
The first local replay outputs are retained in `preflight/`; the replay script
was then changed to force operator imports from the oracle checkout and record
its own source hash before the final results above were produced. No reviewed
implementation file changed in this replay task. The original first-round
three-arm failure outputs remain outside this directory at their original paths.

Real commission, funding, net return, maximum drawdown and positive-candidate to
live latency remain `UNKNOWN` because the required real event/cost path is absent.
