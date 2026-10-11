# Worker182 Actual Failed Diagnostic

Observed 2026-10-12 00:31:29 Asia/Shanghai (2026-10-11 16:31:29 UTC).

This is the terminal record of one real Hub-to-Worker diagnostic, not a research result or an acceptance of full-D capacity.

- Task: `qf-r10r2-claimed-preflight182-v4-20261012-001`.
- Canonical registration/claim/result: 7460 / 7462 / 7463.
- Result: FAILED, before engine or admission. Elapsed claim-to-result: 8.903209 seconds. Non-timeout is established by the original child field, not inferred from elapsed time.
- First preserved predicate: `readonly_native_directory_stream_UNSUPPORTED`, operation directory, root ordinal 4, source SHA256 `4afd0fb047a7ce03772bce7dab3d424b9f652673fa702959d883e5ac5440d0ed`.
- `SAFE_CAPTURE_ORIGINAL.json` is the complete bounded safe collector output. It is not the private result body. The private 4343-byte original remains on Main/Hub; only its identity and custodial index are shared.
- `../actual-caller/RECONSTRUCTION.json` maps all 41 fixed caller members to exact repository bytes or the retained large package. The ZIP is not duplicated into Git.
- `../review/exact-caller-r1/REVIEW.json` qualifies only the actual one-shot caller. `../review/actual-terminal-r1/REVIEW.json` independently qualifies the failed evidence chain, not native PASS.

The initial ingest SSH connection ended before a confirmation reached Main. Main reconciled the original systemd unit and persisted intent; it did not issue a second ingest. `INGEST_RESULT.json` is the confirmed original outcome. The collector's successful return means collection succeeded, not that Worker passed.

## Source Mechanism to Verify

Microsoft documents `FileStreamInfo` as class 7 and directs callers to inspect `GetLastError` after failure. Its remarks distinguish the no-stream `ERROR_HANDLE_EOF` case. The frozen source currently maps a zero return directly to the generic unsupported predicate. The actual Windows error has not been captured in this run. Neither a wrong enum constant nor a Windows capability failure has been established.

Source: [GetFileInformationByHandleEx](https://learn.microsoft.com/en-us/windows/desktop/api/winbase/nf-winbase-getfileinformationbyhandleex), read 2026-10-12 BJT.

The original Cloud thread owns the correction and applicable counterexamples. Main owns integration. Preserve the failed run; do not rerun unchanged code, weaken handles/identity checks, skip a directory, or assign zero to unknown occupancy. No grant, paid-model request, Freqtrade switch, trading permission, or economic result is created by this receipt.
