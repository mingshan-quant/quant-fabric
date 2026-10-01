#!/usr/bin/env python3
"""Regression checks for the V1.1.23.84 metadata-preflight correction.

The checks run against the staged Worker source before publication.  They do
not contact an exchange or a Hub endpoint.
"""

import importlib.util
import json
import tempfile
from pathlib import Path


SOURCE = Path(__file__).with_name("local_worker_client.py")


def load_module():
    spec = importlib.util.spec_from_file_location("qf_worker_v84", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def metadata_contract(filename):
    return {
        "deterministic_validator_metadata": {
            "bundle_filename": filename,
            "schema_version": "not-the-real-contract",
        }
    }


def main():
    module = load_module()
    worker = object.__new__(module.LocalWorker)
    with tempfile.TemporaryDirectory() as tempdir:
        valid_name = worker._prepare_deterministic_validator_metadata(
            metadata_contract("validator_metadata_bundle_v1.json"),
            Path(tempdir),
            ["BNB/USDT:USDT"],
            "futures",
        )
        invalid_name = worker._prepare_deterministic_validator_metadata(
            metadata_contract("validator_metadata_bundle_v1.txt"),
            Path(tempdir),
            ["BNB/USDT:USDT"],
            "futures",
        )
    if "metadata_bundle_filename_invalid" in valid_name.get("errors", []):
        raise AssertionError("valid_json_filename_rejected")
    if "metadata_bundle_filename_invalid" not in invalid_name.get("errors", []):
        raise AssertionError("invalid_filename_accepted")
    sanitized = worker._safe_deterministic_metadata_error_codes(
        ["metadata_bundle_filename_invalid", "https://example.invalid/private?token=secret"]
    )
    if sanitized != [
        "metadata_bundle_filename_invalid",
        "metadata_materialization_failed",
    ]:
        raise AssertionError("metadata_error_sanitization_failed")
    source = SOURCE.read_text(encoding="utf-8")
    if 'command = ["not_executed", "input_preflight_blocked"]' not in source:
        raise AssertionError("blocked_preflight_command_record_missing")
    if source.find("if input_ready:") > source.find(
        "command = self._freqtrade_execution_command"
    ):
        raise AssertionError("freqtrade_command_constructed_before_preflight")
    print(json.dumps({
        "status": "pass",
        "worker_version": module.VERSION,
        "valid_filename_passes_preflight_syntax": True,
        "invalid_filename_fails_preflight_syntax": True,
        "metadata_error_sanitized": True,
        "blocked_preflight_has_no_runnable_command": True,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
