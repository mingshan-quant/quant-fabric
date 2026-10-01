"""Inert replay of R23's retained recovery source, without production access."""
import ast
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from unittest.mock import patch


def recovery_source(invocation):
    argument = next(a for a in invocation["args"] if a.startswith("--property=ExecStopPost="))
    expression = shlex.split(argument.split("=", 2)[2])[2]
    tree = ast.parse(expression, mode="eval")
    assert isinstance(tree.body, ast.Call) and tree.body.func.id == "exec"
    return ast.literal_eval(tree.body.args[0])


def run(source):
    original = Path
    results = []
    for case in ("failed_owned_lock", "failed_foreign_lock", "completed", "start_failure", "wrong_pointer"):
        with tempfile.TemporaryDirectory(prefix="qf-recovery-lock-") as directory:
            base = original(directory).resolve()
            old, new = base / "old", base / "new"
            old.mkdir(); new.mkdir()
            current, transaction, lock = base / "current", base / "transaction.json", base / "lock"
            current.symlink_to(base / "foreign" if case == "wrong_pointer" else new)
            transaction.write_text(json.dumps({"completed": case == "completed", "maintenance_pid": "fixture-pid"}))
            lock.write_text("other-pid" if case == "failed_foreign_lock" else "fixture-pid")
            mapping = {
                "/opt/quant-fabric/08_backups/g1g2-hermes-upgrade-20260927/cutover-r23/transaction.json": transaction,
                "/opt/quant-fabric/06_services/hermes/hermes-agent": current,
                "/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.3-345cd2b057a45-20260919": old,
                "/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged": new,
                "/tmp/quant_fabric_qq_soul_healthcheck.lock": lock,
            }

            def mapped(value):
                assert value in mapping, "Unexpected recovery path"
                return mapping[value]

            failure = subprocess.CalledProcessError(1, ["systemctl", "start"]) if case == "start_failure" else None
            error = None
            with patch("pathlib.Path", side_effect=mapped), patch("socket.gethostname", return_value="cloud-hub-01"), patch("subprocess.run", side_effect=failure) as start:
                try:
                    exec(compile(source, "retained-r23-recovery", "exec"), {})
                except (AssertionError, subprocess.CalledProcessError) as exc:
                    error = type(exc).__name__
            if case == "wrong_pointer":
                assert error == "AssertionError" and start.call_count == 0 and lock.exists()
            elif case == "start_failure":
                assert error == "CalledProcessError" and current.resolve() == old and lock.exists()
            elif case == "completed":
                assert error is None and start.call_count == 0 and current.resolve() == new and not lock.exists()
            else:
                assert error is None and current.resolve() == old and start.call_count == 1
                assert lock.exists() == (case == "failed_foreign_lock")
                start.assert_called_once_with(["systemctl", "start", "hermes-gateway-cloud-hub.service"], timeout=60, check=True)
            results.append({"case": case, "passed": True, "observed_error": error, "lock_retained": lock.exists(), "start_calls": start.call_count})
    return results


if __name__ == "__main__":
    invocation = json.loads(Path(sys.argv[1]).read_text())
    source = recovery_source(invocation)
    result = {
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "source_scope": "R23 retained Python recovery body; corrected argv transport tested separately in R28",
        "cases": run(source),
        "limitations": ["Inert fixture, not production Hermes restart or database restore", "Baseline start failure remains an explicit failure and retains maintenance lock; no recovery success is claimed"],
    }
    print(json.dumps(result, indent=2))
