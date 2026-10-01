"""Execute only the pinned wrapper's maintenance AST with all effects mocked.
No wrapper main(), Hub calls, systemctl, real locks or subprocesses are run.
"""
import ast
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from datetime import datetime, timezone

SOURCE = Path(__file__).resolve().parents[2] / "run_versioned_probe_r9.py"
raw = SOURCE.read_bytes()
assert hashlib.sha256(raw).hexdigest() == "94856eacc9cf95ed6f3d84184ae5dbd45a2eadac3a3663e22608c5a8e2732764"
tree = ast.parse(raw)
main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
selected = [n for n in main.body if n.lineno == 92 or 96 <= n.lineno <= 142]
assert selected[0].lineno == 92 and selected[1].lineno == 96 and selected[-1].lineno == 142
body = ast.Module(body=[ast.FunctionDef(name="exercise",
    args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
    body=selected, decorator_list=[])], type_ignores=[])
code = compile(ast.fix_missing_locations(body), str(SOURCE), "exec")


def scenario(mode):
    root = Path("/MOCK/ROOT")
    out = Path("/MOCK/OUT")
    events, saved = [], {}
    units = ["crond.service", "quant-fabric-self-operating-daemon.service",
             "cloud-hub-api.service", "cloud-hub-api-tls.service"]
    states = {unit: {"ActiveState": "active", "MainPID": "123"} for unit in units}
    restoring = False

    def systemctl(action, *names, **kwargs):
        nonlocal restoring
        events.append(action)
        if action == "stop":
            for unit in names:
                states[unit] = {"ActiveState": "inactive", "MainPID": "0"}
        else:
            restoring = True
            if mode == "start_timeout":
                # A partially completed systemd start before client timeout.
                states[names[0]] = {"ActiveState": "active", "MainPID": "234"}
                raise subprocess.TimeoutExpired(["systemctl", "start", *names], 90)
            for unit in names:
                states[unit] = {"ActiveState": "active", "MainPID": "234"}

    def services():
        events.append("services")
        if restoring and mode == "readback_failure":
            raise subprocess.CalledProcessError(1, ["systemctl", "show"])
        return {key: dict(value) for key, value in states.items()}

    @contextmanager
    def locks(paths):
        tag = "outer" if paths == [Path("/MOCK/outer.lock")] else "inner"
        events.append(tag + "-held")
        try:
            yield lambda: None
        finally:
            events.append(tag + "-released")

    @contextmanager
    def anchor(root):
        events.append("anchor-open")
        try:
            yield
        finally:
            events.append("anchor-close")

    def run(*args, **kwargs):
        events.append("replay")
        return SimpleNamespace(returncode=1 if mode == "replay_failure" else 0,
            stdout=b'{"status":"READ_ONLY_HISTORICAL_REPLAY"}', stderr=b"")

    def save(path, value):
        name = path.name
        assert name not in saved
        saved[name] = value
        return {"path": str(path)}

    class Captured:
        def __truediv__(self, name):
            return SimpleNamespace(stat=lambda: SimpleNamespace(st_size=1))

    h = SimpleNamespace(UNITS=units, LOCKS=[Path("/MOCK/outer.lock")],
                        systemctl=systemctl, services=services,
                        active_tasks=lambda: [], consumers=lambda names: [])
    env = {"H": h, "G": SimpleNamespace(existing_locks=locks, canonical_read_anchor=anchor),
           "ROOT": root, "OUT": out, "Path": Path, "consumers": set(),
           "protected_paths": [root / "source.py"], "protected": {str(root / "source.py"): "fixed"},
           "sha": lambda path: "fixed", "save": save, "command": ["MOCK_REPLAY"],
           "time": SimpleNamespace(monotonic=lambda: 1.0), "json": json,
           "subprocess": SimpleNamespace(run=run, DEVNULL=-3),
           "pause_started": None, "result": None, "error": None,
           "datetime": datetime, "timezone": timezone, "captured": Captured(),
           "spec": {"sources": [{"path": "source.py"}]}, "print": lambda *args: None}
    exec(code, env)
    raised, returned = None, None
    try:
        returned = env["exercise"]()
    except Exception as exc:
        raised = type(exc).__name__
    return {"mode": mode, "returned": returned, "raised": raised,
            "saved": sorted(saved), "events": events, "states": states}


results = [scenario(mode) for mode in
           ("success", "replay_failure", "start_timeout", "readback_failure")]
success, failed_replay, start_timeout, readback = results
assert success["returned"] == 0 and "resumed.json" in success["saved"]
assert failed_replay["returned"] == 1 and "failure.json" in failed_replay["saved"]
assert "resumed.json" in failed_replay["saved"]
for result in (start_timeout, readback):
    assert result["raised"] is not None
    assert not ({"failure.json", "resumed.json", "summary.json"} & set(result["saved"]))
    assert result["events"][-1] == "outer-released"
assert any(state["ActiveState"] == "inactive" for state in start_timeout["states"].values())
print(json.dumps({"status": "RESTORATION_FAILURE_GAP_REPRODUCED", "source_sha256":
    hashlib.sha256(raw).hexdigest(), "execution": "MOCKED_AST_ONLY", "external_calls": 0,
    "scenarios": results}, indent=2))
