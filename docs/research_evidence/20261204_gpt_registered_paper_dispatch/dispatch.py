"""Replay the resident dispatch decision without contacting any node or signing an order."""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch


def pinned(root):
    path = root / "core/producer/refresh_hub_status.py"
    raw = path.read_bytes()
    actual = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    if actual != "f453e0ee2bf36a1946b06be93ae8ffadc94ee7a0":
        raise ValueError("transport source does not match frozen main")


def run_case(transport, feedback, summary, forward, receipts_done, pause):
    with tempfile.TemporaryDirectory() as path, ExitStack() as context:
        root = Path(path)
        transport.S.atomic(root / "state/research_control.json", {
            "schema_version": 1, "pause_new": False, "pause_upload": pause
        })
        # Supply the prior stages of the cycle; transport and other jobs never reach a network.
        for module, results in [
            (transport, {"native_reconcile_results": {"complete": True},
                         "native_reconcile_packages": {"complete": receipts_done},
                         "_native_ack_pending": None, "native_signed_get": b"{}",
                         "native_replay_saved_result": {"state": "FIXTURE"},
                         "native_prepare_forward_paper": {"state": forward},
                         "native_prepare_h9_package": {}, "native_upload_h9_package": {}}),
            (feedback, {"transport_cursor": {"fetch_cursor": 0, "remote_ack_cursor": 0},
                        "validate_transport_page": {"ack_cursor": 0},
                        "receive_transport_page": {"events": 0, "has_more": False}}),
            (summary, {"publish_closed_day": {}})
        ]:
            for name, value in results.items():
                context.enter_context(patch.object(module, name, return_value=value))
        if forward == "NEEDS_EVIDENCE":
            transport.native_prepare_forward_paper.return_value["missing"] = [
                "return_prepare_current_paper_observation_missing"]
        original = transport.native_prepare_nominated_development
        calls = context.enter_context(patch.object(transport, "native_prepare_nominated_development",
                                                   wraps=original))
        result = transport.native_cycle(root, signer=object(), opener_factory=None)
        # No nominations exist in the temporary root and no signing key is supplied.
        expected = "NO_DEVELOPMENT_NOMINATIONS" if receipts_done and not pause else "DEVELOPMENT_NOMINATIONS_HELD"
        actual = result["development_nominations"]["state"]
        assert actual == expected and calls.call_count == int(receipts_done and not pause)
        return {"forward": forward, "previous_package_receipts_complete": receipts_done,
                "upload_paused": pause, "nomination_reader_calls": calls.call_count,
                "nomination_reader_state": actual}


def main():
    source = Path(sys.argv[1]).resolve()
    pinned(source)
    sys.path[:0] = [str(source), str(source / "core/producer")]
    import consume_feedback
    import refresh_hub_status
    from producer import native_daily_summary
    cases = [("PREPARED_UNSIGNED", True, False), ("NEEDS_EVIDENCE", True, False),
             ("NEEDS_EVIDENCE", False, False), ("NEEDS_EVIDENCE", True, True)]
    rows = [run_case(refresh_hub_status, consume_feedback, native_daily_summary, *case) for case in cases]
    print(json.dumps(rows, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
