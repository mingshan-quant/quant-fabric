#!/bin/sh
# Render the one release path from the fixed Git publication before installing.
exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -IB -c 'import sys;sys.path.insert(0,"__QF_LIVE_RELEASE__");from executor.live_ctl import main;main()' "$@"
