"""Pure argv definition only. Never starts systemd or creates an execution intent."""
import re
from pathlib import Path

HUB = Path("/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release184-v6/main-transport")
PYTHON = "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python"

def command(actual_unit, phase, actual_review_sha):
    if type(actual_unit) is not str or re.fullmatch(r"qf184-[a-z0-9][a-z0-9-]{1,100}", actual_unit) is None:
        raise ValueError("actual_planned_unit_required")
    if type(actual_review_sha) is not str or re.fullmatch("[0-9a-f]{64}", actual_review_sha) is None:
        raise ValueError("actual_review_sha_required")
    if phase == "publication":
        inner = [PYTHON,"-I","-S","-B",str(HUB/"orchestration/run_publication184.py"),
                 "--review-sha256",actual_review_sha]
    elif phase in ("dryrun","ingest"):
        inner = [PYTHON,"-B",str(HUB/"run_bounded184.py"),phase,"--attempt","1",
                 "--review-sha256",actual_review_sha]
    else:
        raise ValueError("fixed_main_phase")
    return ["systemd-run","--no-block","--unit="+actual_unit,
            "--property=Type=oneshot","--property=RemainAfterExit=yes",
            "--property=Restart=no","--property=TimeoutStartSec=210",
            "--property=UMask=0077"]+inner

def plan(actual_unit, phase, actual_review_sha):
    return {"argv":command(actual_unit,phase,actual_review_sha),
            "precondition":"Actual applicable review and Main original O_EXCL launch intent, same unit/argv",
            "outer_custody":"Main existing create-only launch intent; this pure helper does not implement or replace it",
            "launch_exit0":"ASYNCHRONOUS_SUBMISSION_ONLY_NOT_BUSINESS_SUCCESS",
            "on_ambiguous_launch":"Bounded read-only same-unit and original intent/RETURN/canonical reconciliation, no retry",
            "terminal_readback":["Same actual unit Restart/Result/ExecMainStatus/start/end",
                                 "Original inner LAUNCH_INTENT.json, RETURN.json and stdout length/hash",
                                 "Actual reviewed business phase receipt and canonical floor"],
            "automatic_retry":False, "unit_change_to_evade_intent":False,
            "Windows_or_Host_control":False}

if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--phase", choices=("publication", "dryrun", "ingest"), required=True)
    parser.add_argument("--review-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(plan(args.unit, args.phase, args.review_sha256), sort_keys=True, indent=2))
