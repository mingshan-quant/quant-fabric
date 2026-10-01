"""Main-only post-activation eligibility check; no apply/rollback CLI or dispatch."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import sys
import types


ROOT = Path("/opt/quant-fabric")
N = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research-operating-20260913"
STATE = N / "publication115/transaction-114-to-115"
PUBLISHER = N / "publication115/publish_worker_v115.py"
HELPER = Path(__file__).resolve().with_name("post_activation_rollback.py")
HELPER_SHA256 = "7e279f6099a7a49474097d32617debf2067aa26d6f95bb42650b22e76769341e"
ROOT_SHA256 = "ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d"
TRANSACTION_SHA256 = "d40c0b38019ba51493517d4d31bbfb376af59d32d453562bd0159276e18489b7"
INVENTORY_SHA256 = "920a4c5a3fcd2d04bccb9f64d818781479548ff8adad0cf31fd9ac7c878bbd00"


class Refused(RuntimeError):
    pass


def require(value, code):
    if not value:
        raise Refused(code)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def regular(path):
    require(stat.S_ISREG(path.lstat().st_mode), "NONREGULAR_INPUT")
    return path.read_bytes()


def load_helper():
    raw = regular(HELPER)
    require(digest(raw) == HELPER_SHA256, "FROZEN_HELPER_HASH_MISMATCH")
    module = types.ModuleType("pinned_recovery115_for_dry_run")
    module.__file__ = str(HELPER)
    exec(compile(raw, str(HELPER), "exec"), module.__dict__)
    return module


def run(runtime_instance):
    require(isinstance(runtime_instance, str) and 0 < len(runtime_instance) <= 512
            and not any(c in runtime_instance for c in "\r\n\x00"), "EXPLICIT_RUNTIME_INSTANCE_REQUIRED")
    transaction_raw = regular(STATE / "transaction.json")
    require(digest(transaction_raw) == TRANSACTION_SHA256, "PUBLISHED_TRANSACTION_HASH_MISMATCH")
    transaction = json.loads(transaction_raw)
    require(transaction.get("root") == str(ROOT) and transaction.get("root_sha256") == ROOT_SHA256,
            "PUBLISHED_ROOT_BINDING_MISMATCH")
    require(digest(canonical(transaction["preimage"])) == INVENTORY_SHA256,
            "PUBLISHED_PREIMAGE_INVENTORY_MISMATCH")
    require(digest(regular(ROOT / "00_root_seed/current_root_package.json")) == ROOT_SHA256,
            "CURRENT_ROOT_CHANGED")
    helper = load_helper()
    result = helper.recover(ROOT, STATE, 115, ROOT_SHA256, TRANSACTION_SHA256,
                            runtime_instance, apply=False, publisher_path=PUBLISHER)
    require(result.get("status") == "DRY_RUN_ELIGIBLE" and result.get("task_created") is False,
            "UNEXPECTED_DRY_RUN_RESULT")
    return {**result, "invocation_contract": "pinned_live_dry_run_115_v1",
            "preimage_inventory_sha256": INVENTORY_SHA256,
            "production_apply": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-runtime-instance-id", required=True)
    args = parser.parse_args(argv)
    try:
        result = run(args.expected_runtime_instance_id)
    except Exception as exc:
        result = {"status": "REFUSED_OR_FAILED", "error_type": type(exc).__name__,
                  "production_apply": False, "task_created": False,
                  "windows_recovery": "NOT_RUN"}
        if type(exc) is Refused:
            result["reason"] = str(exc)
        print(json.dumps(result, sort_keys=True))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
