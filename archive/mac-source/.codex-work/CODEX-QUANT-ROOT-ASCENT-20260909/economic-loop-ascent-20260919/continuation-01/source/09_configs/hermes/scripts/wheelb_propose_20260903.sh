#!/bin/bash
cd /opt/quant-fabric
echo "=== frontend propose (WHEEL B) ==="
python3 10_scripts/strategy_research_frontend.py 2>&1 | tail -80