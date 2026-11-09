#!/bin/sh
# Render the one release path from the fixed Git publication before installing.
exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -IB -c 'import json,runpy,sys;from pathlib import Path;d=json.loads(Path("/opt/quant-fabric/09_configs/research_executor_v1/live_deployment.json").read_bytes());sys.path.insert(0,d["release_root"]);runpy.run_path("__QF_LIVE_RELEASE__/executor/live_ctl.py",run_name="__main__")' "$@"
