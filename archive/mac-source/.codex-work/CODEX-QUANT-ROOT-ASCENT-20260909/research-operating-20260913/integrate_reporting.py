"""Integrate the two completed branches under their existing consumer locks."""
import hashlib
import json
from pathlib import Path
import sys
from context import B, REMOTE, PY, run, save, stage_files


def main(mode):
    report = json.loads((B / "report/paired-successor/STAGED-DELIVERY.json").read_bytes())
    evolution = json.loads((B / "evolution/stage-successor-manifest.json").read_bytes())
    assert report["tests"] == 120 and evolution["tests"]["passed"]
    rows = []
    for r in report["changes"]:
        p = Path(r["staged"])
        rows.append({"target": r["target"].removeprefix("/opt/quant-fabric/"),
                     "source": str(p.relative_to(B)), "before_sha256": r["live_preimage_sha256"],
                     "after_sha256": r["successor_sha256"]})
    for r in evolution["changes"]:
        rows.append({"target": r["target"].removeprefix("/opt/quant-fabric/"),
                     "source": "evolution/" + r["stage"]["path"],
                     "before_sha256": r["preimage"].get("sha256"),
                     "after_sha256": r["stage"]["sha256"], "mode": int(r["install_mode"], 8)})
    order = ["reporting_dimensions.py", "operating_report.py", "reporting_snapshot.py",
             "evolution_sentinel.py", "third_eye_breathing_cycle.py", "owner_attention_gate.py",
             "hub_cognitive_observer.py", "evolution_sentinel.sh"]
    rows.sort(key=lambda r: order.index(Path(r["target"]).name))
    for r in rows:
        assert hashlib.sha256((B / r["source"]).read_bytes()).hexdigest() == r["after_sha256"]
    plan = {"batch": "report-evolution", "root_pointer_sha256":
            "ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d",
            "existing_locks": ["/run/lock/quant-fabric-daily-report-v6.lock",
                "/run/lock/quant-fabric-canonical-control-cycle.lock",
                "/opt/quant-fabric/14_ledgers/.owner_attention_delivery.lock"], "files": rows}
    save("report-evolution-plan.json", plan)
    stage_files([B / "deploy_hub_delta.py", B / "report-evolution-plan.json"] +
                [B / r["source"] for r in rows])
    result = run("BASE=" + repr(REMOTE) + "\nMODE=" + repr(mode) + r'''
import json,subprocess,sys
from pathlib import Path
base=Path(BASE)
p=subprocess.run([sys.executable,'-B',str(base/'deploy_hub_delta.py'),'--stage',BASE,
 '--plan',str(base/'report-evolution-plan.json'),'--mode',MODE],text=True,capture_output=True,timeout=60)
print(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}))
''')
    save("report-evolution-" + mode + "-transport.json", result)
    assert result["returncode"] == 0, result
    print(json.dumps(result))


if __name__ == "__main__":
    main(sys.argv[1])
