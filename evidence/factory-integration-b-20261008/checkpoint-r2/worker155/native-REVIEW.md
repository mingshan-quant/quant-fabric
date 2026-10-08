# Worker155 Activation Independent Observation

{
  "observation_utc": "2026-10-08T18:15:19.969701+00:00",
  "verdict": "BOTH002_ACTUALLY_CLAIMED_AND_TERMINAL_NO_CLAIM_STALL_EVIDENCE",
  "node": {
    "timestamp": "2026-10-08T18:14:28.856617+00:00",
    "last_seen": "2026-10-08T18:14:28.100240+00:00",
    "worker_version": "1.1.23.155",
    "runtime_source_hash": "42334faea1cd61eb5b3e09d24cae1c7ac097e972df12bdf2acc84fe2c06cf6bb",
    "package_hash": "f932d56f5fbb69d6c0dddb8ad4b1d1781bd264c42bb4c6b3e6bd938059e71307",
    "runtime_instance_id": "94854e5f72004e8ca6050efbcf44b6bc",
    "runtime_pid": 10716,
    "startup_owner": "task_scheduler_worker_host",
    "current_task": "",
    "current_task_status": null,
    "task_poll_interval_sec": null,
    "timestamp_age_seconds": 51.113084,
    "last_seen_age_seconds": 51.869461
  },
  "tasks": [
    {
      "task_id": "qf-factory-integration-20261008-b-snapshot-002",
      "claim_time": "2026-10-08T18:12:54.092579+00:00",
      "claim_commit": 6465,
      "lease_expires_at": "2026-10-08T18:27:54.092635+00:00",
      "lease_seconds": 900,
      "generation": "94854e5f72004e8ca6050efbcf44b6bc",
      "terminal_time": "2026-10-08T18:13:00.411016+00:00",
      "terminal_commit": 6467,
      "result_status": "success",
      "fence": "lease_fence_match",
      "attestation": "VERIFIED",
      "result_metadata": {
        "task_id": "qf-factory-integration-20261008-b-snapshot-002",
        "event": "task_result",
        "timestamp": "2026-10-08T18:13:00.410868+00:00",
        "status": "success",
        "result_id": "result:e289b89842dbd2cbad588b1abee49237ec8d54beba3d3b2768418ed12642ac42",
        "producer_attestation_status": "VERIFIED",
        "_v8_commit_seq": 6467,
        "details_projection": {
          "failure_stage": null,
          "phase": "SNAPSHOT_OBSERVED_NOT_ACCEPTANCE",
          "status_ok": true,
          "no_model_call": true,
          "engine_started": false,
          "worker_version": "1.1.23.155",
          "source_sha256": "42334faea1cd61eb5b3e09d24cae1c7ac097e972df12bdf2acc84fe2c06cf6bb"
        },
        "claim_id_sha256": null,
        "record_line_json_sha256": "2925f2ef1c3b7936741645aa668b284dcd7087ce651fed4006007174c1c271c5"
      }
    },
    {
      "task_id": "qf-ft-upgrade-capacity-20261007-windows-private-preflight-002",
      "claim_time": "2026-10-08T18:13:08.289757+00:00",
      "claim_commit": 6468,
      "lease_expires_at": "2026-10-08T18:28:08.289818+00:00",
      "lease_seconds": 900,
      "generation": "94854e5f72004e8ca6050efbcf44b6bc",
      "terminal_time": "2026-10-08T18:13:14.233698+00:00",
      "terminal_commit": 6470,
      "result_status": "failed",
      "fence": "lease_fence_match",
      "attestation": "VERIFIED",
      "result_metadata": {
        "task_id": "qf-ft-upgrade-capacity-20261007-windows-private-preflight-002",
        "event": "task_result",
        "timestamp": "2026-10-08T18:13:14.233576+00:00",
        "status": "failed",
        "result_id": "result:f43713edcdc7d40f79f14a27d2a5e2c99cf04838169a2589d3ed22107af432c3",
        "producer_attestation_status": "VERIFIED",
        "_v8_commit_seq": 6470,
        "details_projection": {
          "first_cause": "hardlink_rejected",
          "failure_stage": "FIXED_EXECUTABLE_PHYSICAL_CUSTODY",
          "phase": "PREFLIGHT_HELD",
          "status_ok": false,
          "no_model_call": true,
          "engine_started": false,
          "worker_version": "1.1.23.155",
          "source_sha256": "42334faea1cd61eb5b3e09d24cae1c7ac097e972df12bdf2acc84fe2c06cf6bb"
        },
        "query_diagnostic": {
          "pid": null,
          "started_at_utc": null,
          "executable": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
          "first_cause": "hardlink_rejected",
          "validation": {
            "substep": "FIXED_EXECUTABLE_PHYSICAL_CUSTODY",
            "link_count": 2,
            "device": 3264763419,
            "file_id": 3940649674397796,
            "bytes": 495616,
            "reparse_point": false,
            "symbolic_link": false,
            "regular_file": true,
            "content_read": false,
            "content_read_attempted": false,
            "content_validation_complete": false,
            "query_process_started": false,
            "hardlink_exception": false
          }
        },
        "claim_id_sha256": null,
        "record_line_json_sha256": "a345156a1403b1fb464e40cf3fe34cd8a053726ad23162735015005f6997cef5"
      }
    }
  ],
  "pending_explanation": "Existing higher-priority98 180-second lease canary occupied worker; snapshot/private priority30 claimed after it completed. Busy observation and ledger timing support normal queueing, not a persistent update handoff/governance/API fault"
}

Read-only bounded ledger/journal projection, not full cryptographic attestation or native installation acceptance. No claim API called, no secrets/outbox, no changes. Raw commands, failed collector stderr and successful originals retained.
