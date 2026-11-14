# Read-only audit of loaded Hermes and Freqtrade versions

Report the observation time and distinguish installed source, loaded process,
upstream release and untested upgrade candidate. A source version or symlink
alone does not establish the running version.

- Hermes: read the gateway systemd MainPID, then that process executable, cwd
  and mapped dependency paths. Resolve `06_services/hermes/hermes-agent` and
  compare its source identity with the loaded SDK and selected PM environment.
- Daily sender: read the active binding under `10_scripts/.qf-report-closure/`
  and its natural delivery receipt; it can select a different interpreter.
- Freqtrade: read the actual managed process/container, selected run and loaded
  engine evidence. An old CLI, source directory or historical backtest does not
  prove the current engine version.
- With file-only access, use accessible `/proc` metadata and existing current
  bindings/receipts. State inaccessible or stale evidence explicitly; do not
  infer a loaded version from a Git branch, tag list or package file alone.
- Verify an upstream stable release through the official release source when
  needed. A commits-behind count is not a version or an upgrade requirement.

Do not launch an old generation selector, refresh a registry, send a test
message or change SDK/environment selection merely to audit a version. Keep
the current service HOME, identity, memory and authorization; retain one
compatible stopped recovery version without enabled triggers. If the required
process or binding evidence is unavailable, report UNKNOWN and its exact gap.
