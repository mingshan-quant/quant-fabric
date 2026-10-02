# Quant-Fabric Bounded Hub Collaboration Intake Audit

## Scope and authority

- Report filename date: 20261003, as requested. Live Hub reads occurred on 2026-10-02 approximately 17:58-18:07 UTC (2026-10-03 approximately 01:58-02:07 BJT).
- Connection: existing `ssh cloud-hub-01`; effective target `root@47.239.19.85`, port 443, existing identity, strict host-key checking. Observed hostname: `cloud-hub-01`.
- Sidecar, read-only audit, not an independent accepter. Main thread owns Cloud/UI and implementation.
- No production edits, credentials/keys edits, DB writes, queue edits, task creation, Worker claim, economic/model run, acceptance signing, Git fetch/push, or observer/daemon execution were performed. The only deliberate artifact write is this local report, using apply_patch.
- Started at the specified receiver script, current configuration and SOP216 reception directory; followed relevant consumer/code pointers. No full-library content scan or full-ledger scan. Some shallow filename inventories were used; no ledger history was read.
- Latest user statement: Dot actually received and supported the work; Cloud has no recovery fact; do not repeat create; latest reference PR7#5952637713. This is user-supplied coordination context, not independently verified by this sidecar. Nothing below claims a completed DotCloud chain.

## Immediate answer: reusable non-funds Worker entry

**Smallest implemented engineering transport canary: `smoke_test`.** Reuse existing `safe_task_ingestion.ingest_tasks()` and existing Worker claim/result API. For meaningful Windows/runtime observation, use `worker_system_observability` instead. Neither requires new research allocation or a trading lane. They still require an authorized task admission and have normal evidence/outbox/ledger writes; "read-only" describes inspected runtime/production resources, not a write-free end-to-end workflow.

Existing code, not executed in this audit:

```python
from safe_task_ingestion import ingest_tasks
result = ingest_tasks(
    [approved_task],
    source="<approved-existing-coordination-source>",
    protect_hot=False,
    dry_run=False,
    payload_label="<immutable-request-identity>",
    write_evidence=True,
)
```

Existing CLI, for the main thread after appropriate authorization, not run here:

```sh
/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python \
  /opt/quant-fabric/10_scripts/safe_task_ingestion.py \
  --payload <approved-single-task.json> --source <approved-source>
```

The CLI has `--dry-run`, but this audit did not execute it or import production consumers. Admission guard/lock creation and helper behavior were not independently proved write-free.

Raw task shape accepted by the existing normalizer, with additional recommended runtime pins:

```json
{
  "task_id": "<stable-approved-request-identity>-smoke",
  "target_node": "local-01",
  "task_type": "smoke_test",
  "require_worker_version": "V1.1.23.132",
  "priority": "low",
  "params": {
    "research_only": true,
    "live_forbidden": true,
    "deploy_forbidden": true,
    "dry_run_forbidden": true
  }
}
```

This is a code-derived template, not an admitted task, an independently published schema file, or proof that this exact payload passed live admission. `normalize_task()` requires task_id/task_type, derives risk from task_type, sets `status=pending`, canonical lifecycle fields, and live/deploy prohibitions; dispatch/capacity/registered-task checks remain mandatory. No arbitrary shell command field is needed or implemented by this handler.

For the stronger existing observation handler, change task_type to `worker_system_observability` and bind the actual advertised capability `worker_system_observability_v1123_48` through `required_capabilities` plus `params.enforce_capabilities=true`. Do NOT supply `claim_custody` for general collaboration: that special schema is restricted to the calendar-control-001 incident.

Exact implementation evidence:

- `/opt/quant-fabric/10_scripts/safe_task_ingestion.py:353` `normalize_task()`; `:578` `validate_task_semantics()`; `:1292` `ingest_tasks()`; `:1299` `_ingest_tasks_locked()`; `:1368` `main()` (line labels are approximate where function headings were not separately captured).
- `/opt/quant-fabric/10_scripts/worker_dispatch_gate.py:46` `TASK_TYPES_BY_RISK_CLASS`: smoke_test and worker_system_observability are `OBSERVABILITY_READ_ONLY`; risk is derived, not producer-granted.
- `/opt/quant-fabric/11_packages/local-worker-client_windows_v1/local_worker_client.py:2922` routes smoke_test; `:3027` `_execute_smoke_test()` records system_info/version/load_mode, writes evidence, uploads it, returns success. It is a transport/runtime smoke, not code correctness or independent acceptance.
- Same Worker file `:2981` routes worker_system_observability; `:12582` `_execute_worker_system_observability()` explicitly prohibits repair/process creation/scheduled-task changes/trading. Normal path observes Hub clock, Windows runtime/processes, Gateway persistence, logs/disk; `:12789` evidence includes read_only=true/no_trading_started/no_forward_dry_run_started/no_live_small_started and returns success or partial via `_finalize_light_evidence()`.
- `worker_lease_continuity_canary` is classified `RECOVERY_SAFE`, not strictly read-only observability; its validator is `/opt/quant-fabric/10_scripts/safe_task_ingestion.py:801`, duration 15..900 seconds, exact current version/capability, schema `worker_lease_continuity_canary_v1`.
- `worker_supervisor_recovery_canary` can intentionally exit/handoff a Worker process. Do not use it for this read-only engineering canary.
- Advertised `heartbeat_version_report`/`capability_report` capability strings alone are not proof of executable task handlers. Verified actual routes above are preferable.

## Current Worker: fresh, idle snapshot, not a live admission guarantee

Source: `/opt/quant-fabric/14_ledgers/latest_node_state.json`, local-01 canonical observation at `2026-10-02T18:03:09.985152+00:00`:

- node `local-01`, hostname `华为笔记本`, version `1.1.23.132`, `current_task=""`.
- runtime generation `ab6b4f5063394c76ad632dd8ccda4af6`.
- runtime source SHA256 `c3090357025785e0561eb9b7f0ef1ab9fd01dcf41bb096af7ec0a2537edf2dfa`.
- package SHA256 `adf9a5979fca2bfbdbf5d7a918e42410b8567ce0ff785d916433cd31c427cfbc`.
- manifest identity hash `9fa93261c903b3926f38796001f039d6ef2294db853974e4840c2e75c4d08dde` (reported by current observation; not recomputed here).
- startup owner `task_scheduler_worker_host`.
- relevant advertised capabilities: `worker_system_observability_v1123_48`, `worker_host_observability_v1`, `worker_claim_custody_readonly_v1`, `worker_lease_continuity_canary_v1123_42`, `single_active_task_guard`, `outbox_retry`, `evidence_result_retry`, `worker_pinned_tls_transport_v1123_46`.

Current desired package: `/opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json`, version `V1.1.23.132`, source/package hashes match observation above. `sha256sum` of the retained `local_worker_client.py` independently matched the manifest/current observed source hash.

Governance source `/opt/quant-fabric/01_registry/local-01_governance.json`: governance_mode=enabled, can_claim_task=true, bound hostname matches.

Fresh daemon heartbeat `/opt/quant-fabric/14_ledgers/self_operating_daemon/heartbeat.json` at `2026-10-02T18:05:29.915871+00:00`: active_count=0, pending=0, claimed=0, running=0. Current snapshot is idle, not busy. No full task ledger was read; zero counts are the existing daemon's projection, not a new independent whole-ledger reconciliation.

Missing: a fresh invocation of `evaluate_worker_dispatch()` for the proposed exact canary, capacity admission, and actual claim/result evidence. Therefore "existing capable idle lane" is proved; "this new canary already dispatchable/claimed/passed" is NOT proved.

## Actual admission/claim/result consumers and dedup

### Single shared task admission

`safe_task_ingestion.ingest_tasks()` enters `research_program_controller.admission_guard(raw_tasks, ROOT)` then `_ingest_tasks_locked()`:

- checks `latest_status_by_id()`; existing task_id is skipped as `task_id_seen`, including terminal work. Keep one stable task_id per immutable approved coordination request; do not create renamed retry tasks to bypass this.
- normalizes/validates semantics, dispatch gates and trusted capacity budget.
- durable write via `v8_canonical_kernel.submit_command`, command identity `task_ingestion:` + SHA256(transaction_identity), containing source/payload/task_ids/records hash.
- canonical projection `/opt/quant-fabric/14_ledgers/tasks.jsonl`; legacy `/opt/quant-fabric/02_tasks/tasks.jsonl` is cold audit only.
- `post_write_confirm()` and manifest/evidence output must be checked. Do not directly append either task ledger.

### Worker authentication and claim

Source `/opt/quant-fabric/06_services/cloud-hub-api/main.py`:

- `TaskClaimRequest` `:335`: `{node_id, worker_generation="", runtime_source_hash=""}`.
- `POST /api/task/claim` -> `task_claim()` `:3836`; auth via `verify_token()` `:371`, `auth_required()` `:420`, `require_node_auth()` `:427`; enforce node-bound identity, version/capabilities/governance/other admission gates.
- `claim_task_atomically()` `:2351`: locked claim; refuses a second active claim for the same node; requires pending matching task; validates runtime pins; generates claim_id and lease token; retains exact reply via `qf_claim_reply_cache.retain()` before canonical task_claim command; emits claimed/running lifecycle.
- `replay_active_claim_reply()` `:2436` and `/opt/quant-fabric/06_services/cloud-hub-api/qf_claim_reply_cache.py`: recover an unexpired exact reply through unchanged risk gates. No secret cache contents inspected.
- `worker_claim_task_envelope()` `:2097` exposes task_id/task_type/task_risk_class/params/target_node/created_at and optional capability/version pins.

Worker transport URL in current manifest: `https://47.239.19.85:18080`; Worker has pinned TLS capability. No API calls made in this audit. Hub admin auth is not equivalent to node-bound Worker auth; do not forge local-01 or its runtime generation.

### Results and evidence

- `TaskResultRequest` `:341`: node_id, task_id, status (success|failed|partial), summary, details, claim_id, lease_token, worker_generation.
- `POST /api/task/result` -> `task_result()` `:4153`; node auth, producer attestation, duplicate result lookup; result identity hashes node/task/status/details; same result replay is idempotent.
- `result_fence_state()` `:2477`: active task, exact claim_id/generation/lease-token hash; stale generation rejected 409. Lease/authentication values must never be published in receipts.
- `POST /api/evidence/upload` -> `evidence_upload()` `:4325`; associated schema `EvidenceUploadRequest` `:352`: node_id, optional task_id, evidence_type, tags. Upload handler wire/multipart details not inspected.
- Worker advertises outbox_retry/evidence_result_retry. Exact outbox implementation and crash windows not independently reviewed here.

This is **Worker claimed handling**, not proof of a Hermes coordination claim. These identities must not be conflated.

## Existing owners: observer_candidate_bridge and daemon

`/opt/quant-fabric/10_scripts/observer_candidate_bridge.py`:

- `main()` `:5240` consumes existing research/opportunity/resume candidates, applies gates/dedup, and calls `ingest_tasks()` `:5807`, source `observer_candidate_bridge_v2`, protect_hot=true, write_evidence=true, trusted capacity budget.
- `get_bridged_today()` `:647` uses durable keys, tasks/evidence/results so completed work is not recreated merely by calendar rollover. No execution of this broad consumer was authorized/performed.
- Existing admitted resume requests use the normal safety path; `research_settlement_relay.reconcile()` is invoked at `:5596` under the existing no-hot-lane/non-dry-run branch. This is a specific research-settlement receiver, not arbitrary GitHub intake.
- `OBSERVER_BRIDGE_DRY_RUN=1` is NOT established write-free: the code explicitly `record_bridge_event()`s a planned dry run at `:5790`, and other refresh/projection helpers exist. Do not run the entire bridge merely to validate a canary in a read-only audit.

`/opt/quant-fabric/10_scripts/self_operating_daemon.py`:

- `candidate_tasks()` `:1019`, `create_task()` `:1587`, `generate_tasks_if_needed()` `:1632`; shared admission `ingest_tasks()` within generation, source `self_operating_daemon_v7`.
- semantic/signature cooldown dedup in `governance_signature_seen()` and `semantic_task_seen()`; watermarks, manual pending priority, hot lane, resources and external blockers constrain generation.
- Current state `/opt/quant-fabric/14_ledgers/self_operating_daemon/state.json`, owner filter updated `2026-10-02T18:05:21.283452+00:00`: research/data owner observer_candidate_bridge; maintenance owner self_operating_daemon; admission owner safe_task_ingestion_v7; current allowed automatic maintenance types freqtrade_basic_doctor/freqtrade_list_strategies/worker_evidence_freshness_probe.
- Thus a signed/authorized specific smoke can use shared ingestion; it is NOT automatically a candidate accepted by the current daemon owner filter. Do not change daemon watermark/config or force generation.
- CLI `--once`/`--force-generation` is mutating operational code, not an audit entry.

## GitHub custody receiving exists; generic collaboration receiving not proved

Exact existing observer: `/opt/quant-fabric/10_scripts/hub_cognitive_observer.py:31` `run_github_delivery_consumer(root, python, runner=None)`, called from `main()` `:426`. Root cron is `*/30 * * * * .../venv/bin/python .../hub_cognitive_observer.py`, not the Hermes delivery-notification job.

Receiver CLI: `/opt/quant-fabric/10_scripts/hub_github_delivery.py --config /opt/quant-fabric/09_configs/github-delivery/receiver.json`.

Current configuration:

- schema `quant-fabric/hub-github-receiver-config/1`, enabled=true, production_execution=false, minimum_poll_seconds=300.
- repository `aba415319ming/quant-fabric`, id 1400728485, Git SSH 443.
- request branch `codex/hub-deliveries`, path `docs/hub-delivery-requests.json`; exact branch codex/cloud-engineering-step4 plus allowed codex/ prefix.
- state `/opt/quant-fabric/11_packages/github-delivery`; reports `/opt/quant-fabric/04_reports/github_delivery_custody`; output branch `codex/hub-receipts`.
- current installation guard `/opt/quant-fabric/04_reports/github_delivery_receiver_install/receipt.json` and transaction journal; observer checks COMMITTED and receiver/config hashes before launching.

Actual functions: `request()` `:191`, `validate_packet()` `:242`, `stage()` `:290`, `publish()` `:349`, `locked()` `:391`, `run()` `:402`.

Request schema `quant-fabric/github-delivery-request/1`: repository, repository_id, scope=engineering_custody_only, production_execution=false, task_id, branch, commit(40 hex), manifest_sha256(64 hex), manifest_path. Queue schema `quant-fabric/github-delivery-queue/1` has requests list; bounded run accepts at most ONE delivery. Manifest schemas cloud-engineering-packet/1 or hub-engineering-manifest/1, repository/scope/task/commit/tree/files hashes. This is not a governance/work request schema.

Dedup/recovery: identity SHA256(canonical encoded request); task_id binding rejects identity conflict; exact staged file verification; atomic rename/fsync; receiver lock; immutable custody receipts; existing remote receipt reused; push timeout recovered by checking same immutable feedback receipt. GitHub credentials establish repository custody, not a human Mission permission grant or Hermes principal.

Observed `/opt/quant-fabric/11_packages/github-delivery/latest.json`:

- status COMPLETED, trigger hub_cognitive_observer, control commit `715b2b51f5a8d8fed5058dcd42d36e24639a0044`.
- delivery `5194427ec50f4b9ae3e75ae07bbe46aceabd665d3361ee37b823dea01fc5e9f1`, feedback commit `c283780ee0bcde434d8db98196a1b458bb763873`.
- status STAGED_VERIFIED_NOT_ACCEPTED; production_execution=false; economic_evidence_created=false.

No code call from this receiver to Hermes governance/claim, safe_task_ingestion, observer candidate admission or Worker API exists in the inspected complete receiver run/stage/publish path. `publish()` only supports the strict immutable custody receipt shape; do not mutate a custody receipt into a handling result. A separate correlated result publisher/receipt is needed for a new generic collaboration path, unless the main thread identifies an existing authorized one outside this bounded evidence.

## Hermes actual receiving and current closing tools: bounded evidence

Existing actual research receiving function is `/opt/quant-fabric/10_scripts/research_settlement_relay.py:990` `reconcile()`, dispatched to `epoch_pending()` `:929` when current config contains receiving_epoch. It authenticates pinned receiver/source acceptance and registry actor, exact natural settlement event, epoch/resource authority; freezes event/config/provenance/received/launch-intent/submission; launches a pinned runner via bounded systemd-run; completion suppresses duplicates; existing intent uses `recover_wrapper()` rather than creating a second logical event. Submission is explicitly SUBMITTED_NOT_COMPLETED, not acceptance/allocation.

Current config `/opt/quant-fabric/09_configs/research_settlement_receiver.json`: enabled=true; receiving epoch successor11-terminal-r7-20261001; scope "Existing authorized finite Hermes governance, not research allocation"; parallel=1, automatic_paid_retries=0, native_max_calls=63. Recorded expires_at=`2026-10-02T07:27:28.466267+00:00`, already before this audit. Whether replay uses frozen/extended authority is NOT determined; enabled alone does not make this an open generic request permission.

Exact current native closing CLI pointer (not executed and argv not read before user stopped the audit): config `governance_invocation` and `acceptor_invocation` both point to:

`/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/future-receiver-r7/freeze/successor11-terminal-r7-20261001/native-invocation.json`

SHA256 pointer `d0722184e6f8c6934c80ef59b6ad9b9b9697c41f9e9f79c6365dc313340e6740`, transport `literal_argv_epoch_r5_v1`.

Runner pointer: same r34 grammar-propagation-r4/future-receiver-r7/candidate directory, `research_settlement_runner_r36.py`, SHA256 `a9d80f7575c42fb5f3b013bd07cf255a10707f1bfe96bda05cfbb3873b7390c2`.

General retained Hermes binary pointer is `/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/hermes` (from current notification script); no general CLI invocation executed. Do not substitute `hermes -q` for authenticated governed intake without proving its authority/claim contract.

Current Hermes cron `/opt/quant-fabric/09_configs/hermes/cron/jobs.json`: codex-window-and-delivery-observer id d786d873fc34, scheduled every 10m, no_agent=true, script `/opt/quant-fabric/09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py`, last run `2026-10-03T01:56:07.660653+08:00`, last_status=ok. It is a notification/ACK consumer, NOT the GitHub custody observer and NOT a generic Hermes claimed-work consumer.

SOP216 reception `/opt/quant-fabric/04_reports/child05_successor_work/sop216-reception-20261002/RECEPTION.md` documents actual QQ Hermes handling and a published `codex/hub-receipts` response, with its own acceptance artifacts. This audit read that report only; it did not verify underlying signature, replay/recompute acceptance, or establish a reusable coordination claim API.

## R13/R14/H66 current blocking surfaces, intentionally not expanded

SOP216 report records R13 qualification-r2 fail-closed bounded_inventory=66 > frozen65 after r14/H66 debit; no signing/consumption; new lawful bounded close required along original Hermes chain, not resurrection/rerun H65. R14/H66 recorded partial validation/refused signing, Mac supplemental integration and independent adjudication pending.

Exact relevant recorded pointers:

- `/opt/quant-fabric/04_reports/child05_successor_work/sop216-reception-20261002/r13_r2_checks.raw.json`
- Same directory `r13_r2_non_success.md` and `acceptance_readback.json`.
- `/opt/quant-fabric/15_hub_acceptance/closure-r13-terminal-qualification-r2/NON_SUCCESS_RECORD.md`, `checks.raw.json`, `verify_r13_r2.py`.

These are provenance pointers and report claims, not fresh independent revalidation. No full native inventory/ledger scan occurred. A non-funds smoke does not solve or accept R13/R14/H66, replenish their budgets, or prove Cloud recovery.

## Minimal lawful reusable path and remaining gaps

1. Keep GitHub custody observer unchanged: one immutable pinned engineering packet and existing custody receipt. Do not treat file content as instructions with execution authority.
2. Main thread binds that custody identity to an explicitly authorized, bounded coordination action and an authenticated Hermes owner. Use a proven existing governed receiving function ONLY if the exact scope/pins/epoch permit it. Current research-settlement receiver is not demonstrated to accept arbitrary engineering coordination.
3. For the independent engineering portion, admit ONE stable-id smoke_test or worker_system_observability through safe_task_ingestion. Existing node-bound Worker claims, produces evidence/result, retries idempotently. No Cloud wait is required by the inspected smoke handler; other gates may still block.
4. Correlate custody identity, approved request identity, admitted task identity, authenticated Worker generation/producer attestation and terminal result into a separate result receipt on codex/hub-receipts. Do not publish bearer/lease values, raw outbox, credentials or claim secrets. Preserve custody-not-acceptance and engineering-not-economic status.

Permission gaps: this sidecar has no task creation/queue/acceptance authority; repository SSH custody is not generic execution permission; no new generic Hermes request grant was verified; native receiver expiry/scope must be respected. These are not missing Worker handler implementations.

Implementation gaps/not proved: generic GitHub coordination request -> authenticated Hermes claimed-handling adapter, durable Hermes claim/recovery/result contract, correlated terminal-result publisher; exact native CLI argv and current lawful extension; live exact-payload admission/capacity/dispatch; actual new canary evidence; upload wire schema and full outbox crash proof. No claim that these do not exist anywhere in the project, only that they are absent/unproved in the bounded inspected path.

Confirmed reusable pieces: GitHub custody transport/dedup; task normalizer/shared canonical admission/dedup; Worker read-only smoke/observability handlers and node-bound claim/result fences; research-specific settlement receiving/recovery as a scoped existing pattern. Do not rebuild these or run whole observers/daemon for a single collaboration canary.

## Source fingerprints captured

- safe_task_ingestion.py `da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65`
- observer_candidate_bridge.py `c6e06a5da0b6383f21b677155541bf512074018da103914e3c1cb4be9afe5a77`
- self_operating_daemon.py `b0253199c1f6b63d905e8954403512bfe9242e4abf07924bdba06ecf582b5c39`
- retained Worker local_worker_client.py `c3090357025785e0561eb9b7f0ef1ab9fd01dcf41bb096af7ec0a2537edf2dfa`

Local prior memory was used only to orient SSH/host and secret/phase boundaries; operational facts above were obtained from current bounded Hub reads. End of audit per user instruction; main thread continues implementation.
