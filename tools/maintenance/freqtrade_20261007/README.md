# Frozen, site-specific maintenance helpers

These helpers preserve the actual reviewed 2026-10-07 deployment and append-only
projection correction. They are not a general deployment service and must not
be replayed against later production state. Live paths and expected hashes are
deliberately fixed; no credential, database or private result-outbox body is included.

Production helper bytes are unchanged. Repository tests only adapt kernel lookup
to the repository root and make the external historical bundle explicit:

```sh
python3 -B -m unittest discover -s tools/maintenance/freqtrade_20261007 -p 'test_*.py' -q
QF_R3_FROZEN_DIR=/absolute/preserved/maintenance-directory python3 -B -m unittest discover -s tools/maintenance/freqtrade_20261007 -p 'test_*.py' -q
```

The first runs69 tests with one explicitly unavailable bundle check skipped.
The second ran all70 successfully on the preserved Mac bundle. Relocation first
exposed21 missing-path/fixture errors; those are packaging failures, not new
production behavior failures. No skip conceals a known failed production check.

The exact real-bundle input and production preimages remain in the Hub maintenance
directory indexed by evidence/freqtrade-onsite-20261007/ADOPTION_20261007T2005.md.
No full live database is required or copied. The small canonical projection fixture
is historical task metadata only; its original byte identity remains pinned.
