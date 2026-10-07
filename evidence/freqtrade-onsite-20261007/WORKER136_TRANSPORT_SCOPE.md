# Worker 136: bounded source transport repair

Status at 2026-10-07 17:49 Asia/Shanghai (09:49 UTC): published;
native updater task `worker-self-update-local-01-001-118` claimed.
Activation and Windows Freqtrade installation are not inferred from claim.

## Preserved failure

Native task 117 failed downloading Worker 135: IncompleteRead after 16,367,616
of 43,107,494 bytes. Canonical result commit 5908 is preserved. Worker 134 was
not replaced; its desired distribution was restored using exact identity checks.
This was not a Freqtrade installation attempt or a research execution.

## Qualified change

Worker 136 carries a declared runtime source subset, not a renamed retry of 135.
The 417 retained files and 365 excluded files account for the entire original
782-file source inventory. Excluded development tests, documentation, upstream
CI and unused build helpers retain size/hash/reason records. The full upstream
archive remains on Mac and Hub; source custody is not discarded.

The subset archive is 932,023 bytes, SHA256
`2ec28f98ccf9260aae931f70a7696527a044bf4fac4db951f7260ddf8cf36461`.
Worker package is 1,264,085 bytes, SHA256
`9dc745f0c21fe96189809f1ac2179c4c79de3130c210eb409633388dbfb5b67c`.
Its manifest file SHA256 is
`9e7839ef4baffcb45bb8f00dc3b62f26d1587479ae511205fd1483e9db5e6d6c`.

Independent source review exercised two offline editable builds. Independent
136 review passed 59 tests, 14 envelope negatives and six r3 inventory mutations.
These qualify this candidate's publication/isolated installation entry only,
not production Freqtrade routing, financial execution or Registry acceptance.

The native API generated task 118 after publication at 17:47 BJT. No second
manual self-update task was dispatched. Reduced transfer size is demonstrated;
the underlying large-response network failure has not been proven repaired.

## Next consumer

The existing WorkerHost/updater owns activation and native startup/lease checks.
After actual version/hash readback, original safe_task_ingestion may admit the
single fixed D-volume candidate install. It does not switch the old runtime.
Full old/new backtesting comparison and production adoption remain separate.
Cloud owns the isolated Backtesting comparison source; Mac owns this installer
and onsite integration. Hub publication, task/result and later acceptance
records remain the authoritative live evidence.
