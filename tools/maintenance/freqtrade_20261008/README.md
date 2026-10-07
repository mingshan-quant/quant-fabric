# Exact 2026-10-08 Maintenance Custody

These site-specific helpers preserve the actually reviewed API R4-r2 deployment,
Worker144 publication and two maintenance result collectors. They are not generic
deployment commands. Do not replay them against current production: their original
paths, source identities, live preimages and exclusion requirements remain fixed.
They deliberately require the external, bounded Hub maintenance bundle indexed by
`evidence/freqtrade-onsite-closeout-20261008/source-manifest.json`.

The deployed Worker source is byte-identical to `runtime/worker/local_worker_client.py`
at VERSION 1.1.23.144. That correction in Git is not another package publication.
The four new lifecycle/health/process modules are running maintenance code;
`qf_freqtrade_core_maintenance.py` is a separate integration candidate, not a
production route or formally accepted research engine.

Safe, isolated clone checks, with no service import, real credentials or network:

```sh
python3 -B tools/maintenance/freqtrade_20261008/verify_custody.py
python3 -B tests/test_api_pending_activation.py
python3 -B tests/test_worker_lifecycle_custody.py
python3 -B tests/test_worker_lifecycle_maintenance.py
python3 -B tests/test_freqtrade_candidate_health.py
```

Do not run broad test discovery. The core candidate's explicit external Cloud
fixture and applicable execution qualifications are described by its own handoff.
Passing the commands above proves limited engineering custody/behavior, not
Hermes signatures, Registry consumption, a Windows Freqtrade research switch,
research throughput or profitability. The original failed tasks and spent
resources remain preserved.
