"""Read Mac runtime, exact owned mirror and LaunchAgent evidence; never pull."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import plistlib
import re
import subprocess

HERE = Path(__file__).resolve().parent
M = HERE.parents[1]
K = M / "knowledge"
ENTRY = Path("/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md")
LABEL = "com.dengmingshan.quant-root-ascent-20260909.knowledge-pull"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


if __name__ == "__main__":
    now = datetime.now(timezone.utc)
    files = {}
    for path in [K / "runtime/last-run.json", K / "runtime/pull-state.json", K / "runtime/return-summary.json", ENTRY]:
        raw = path.read_bytes()
        assert len(raw) <= 128 * 1024
        files[str(path)] = {"sha256": sha(raw), "bytes": len(raw), "text": raw.decode()}
    state = json.loads(files[str(K / "runtime/pull-state.json")]["text"])
    last = json.loads(files[str(K / "runtime/last-run.json")]["text"])
    mirror = files[str(ENTRY)]["text"].encode()
    hub = (HERE / "snapshot/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/latest_handoff.md").read_bytes()
    assert sha((K / "runtime/pull-state.json").read_bytes()) == files[str(K / "runtime/pull-state.json")]["sha256"]
    assert files[str(ENTRY)]["sha256"] == state["entry_sha256"]
    assert mirror.count(hub) == 1 and sha(hub) == state["remote_sha256"]
    if "remote_sha256" in last:
        assert last["remote_sha256"] == state["remote_sha256"]
    plist = Path("/Users/dengmingshan/Library/LaunchAgents") / (LABEL + ".plist")
    plist_raw = plist.read_bytes(); config = plistlib.loads(plist_raw)
    launch = subprocess.check_output(["/bin/launchctl", "print", "gui/501/" + LABEL], text=True, timeout=10)
    logs = subprocess.check_output(["/usr/bin/log", "show", "--last", "30m", "--style", "compact", "--predicate",
        'process == "launchd" AND eventMessage CONTAINS "quant-root-ascent-20260909.knowledge-pull"'], text=True, timeout=20)
    process = subprocess.run(["/usr/bin/pgrep", "-fl", "[m]ac_handoff_pull.py"], text=True, capture_output=True, timeout=5)
    assert process.returncode in (0, 1)
    launch_fields = {}
    for field in ("active count", "state", "runs", "last exit code", "run interval", "job state", "pid"):
        match = re.search(r"^\s*" + re.escape(field) + r" = (.+)$", launch, re.M)
        launch_fields[field] = match.group(1) if match else None
    age = (now - datetime.fromisoformat(state["last_verified_check"])).total_seconds()
    result = {"observed_at": now.isoformat(), "revision": state["remote_revision"],
        "hub_payload_sha256": sha(hub), "mirror_sha256": sha(mirror), "exact_hub_payload_embedded_once": True,
        "mirror_matches_managed_state_hash": True, "last_run": last, "pull_state": state,
        "last_check_age_seconds": age, "natural_interval_seconds": config["StartInterval"],
        "natural_check_overdue_at_observation": age > config["StartInterval"] + 80,
        "launchagent": {"path": str(plist), "sha256": sha(plist_raw), "fields": launch_fields,
            "configured_label": config["Label"], "run_at_load": config["RunAtLoad"]},
        "launchd_log": logs, "matching_current_processes": process.stdout.strip().splitlines(),
        "manual_pull_by_this_subtask": False,
        "invocation_scope": "Contemporaneous launchd completion supports LaunchAgent-owned execution; receipt lacks a trigger-origin field, so timer versus historical external kickstart is not asserted.",
        "files": files}
    name = "mac-proof-" + now.strftime("%Y%m%dT%H%M%SZ") + ".json"
    with (HERE / name).open("x") as handle:
        json.dump(result, handle, ensure_ascii=True, indent=2)
    compact = {k:v for k,v in result.items() if k != "files"}
    compact["proof_path"] = str(HERE / name)
    print(json.dumps(compact, ensure_ascii=False, indent=2))
