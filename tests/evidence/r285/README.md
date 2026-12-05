# R285 simulated DNS wait comparison

Run python3 tests/evidence/r285/R285_DNS.py. The resolver is a local time
simulation, not real DNS. A blocks, B kills isolated subprocesses and D
shares one pending resolver per host with a bounded wait and a short TTL.
The JSON records simulated HTTP starts; no HTTP connection occurs. The Linux
output used network-disabled Freqtrade 2026.11 image 0aca0d03bcdd. Real DNS,
TTL sources, address pinning, SNI and process restart remain unproven.
