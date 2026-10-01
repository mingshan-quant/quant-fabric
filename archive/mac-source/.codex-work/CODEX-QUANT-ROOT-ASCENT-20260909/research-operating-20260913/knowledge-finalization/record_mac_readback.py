"""Read the existing Mac receiver after Hub publication; never start a pull."""
import argparse
from pathlib import Path
import sys

import knowledge_finalize as k


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--inputs-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inputs = k.parse(k.read(args.inputs, args.inputs_sha256, 65536))
    root = Path(inputs["mission_root"]).absolute()
    publication = k.parse(k.reference(root, inputs["publication"]))
    document = k.reference(root, inputs["hub_document"])
    directory = root / "knowledge"
    # These are the already deployed receiver modules, not a second receiver.
    sys.path.insert(0, str(directory))
    mirror = k.load_module(directory / "mac_handoff_pull.py", inputs["mirror_sha256"], "existing_mac_receiver")
    reconcile = k.load_module(directory / "offline_reconcile.py", inputs["reconciler_sha256"], "existing_reconciliation")
    state = k.parse(k.read(directory / "runtime/pull-state.json", limit=65536))
    last = k.parse(k.read(directory / "runtime/last-run.json", limit=65536))
    summary = k.parse(k.read(directory / "runtime/return-summary.json", limit=65536))
    reconcile.validate(summary)
    note = k.read(mirror.ENTRY, limit=65536 + 1024)
    result = k.verify_mac(publication, document, note, state, last, reconcile.render(summary))
    result["source_receipts"] = {"publication": inputs["publication"], "hub_document": inputs["hub_document"]}
    result["existing_receiver_started_by_this_script"] = False
    k.immutable(args.output.absolute(), k.encode(result))
    print(k.encode(result).decode(), end="")


if __name__ == "__main__":
    try:
        main()
    except (k.Error, OSError, ValueError, KeyError) as exc:
        print(k.encode({"status": "MAC_READBACK_NOT_CONFIRMED", "error_type": type(exc).__name__,
                        "code": str(exc) if isinstance(exc, k.Error) else "INPUT_OR_IO_GAP",
                        "action": "WAIT_EXISTING_900_SECOND_RECEIVER_OR_RECONCILE; no new pull or loop started"}).decode(), end="")
        raise SystemExit(3)
