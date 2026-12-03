# R55 external execution counterexamples

Run from the repository root:

```sh
python tests/source_fixtures/r55_external_execution/external_counterexamples.py
python tests/source_fixtures/r55_external_execution/external_freqtrade_path_probe.py
```

Both commands are offline and use only the Python standard library. The first uses explicitly synthetic economic/quantity inputs. The second hashes the unchanged official Freqtrade 2026.11 fixture, extracts original AST methods, and stops at a fake create_order boundary. Neither calls an exchange or writes a trading database.

The official source is from https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/freqtrade/freqtradebot.py, Git blob 1087e90854d4b3233e05f23c9b80098538626b57. It is an unchanged test fixture, not an installed engine. Freqtrade's GPL-3.0 license is retained by this repository at third_party/freqtrade/LICENSE. Current quant-fabric already wraps execute_entry/create_order; the official callback example does not claim that deployed guards are bypassed.
